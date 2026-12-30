"""How long a toast stays (Group 71.6, 2026-12-26).

showToast(msg, type, duration) stayed 2 s for every caller that named no time:
45 of them, 12 error toasts among them ("Network Error", "Failed to load location
data"), gone before a person reads them; nine more error toasts passed 5 s, against
CLAUDE.md's 7 s. Now a toast with no time of its own (or one that isn't a number)
stays 7 s for an error or a warning and 4 s for anything else, a caller's own time
wins, and no error toast in the page's scripts names less than 7 s.

  1. The default, read from the real showToast's own timer, in node.
  2. The canary (offline, no node): in static/js and the templates' inline scripts,
     a toast of type 'error' whose time is a plain number under 7000 is red. It reads
     showToast itself and every function that hands its own arguments on to it (a
     `toast(msg, type, ms)` or a `say(...)` of a module's own), found by reading the
     function, not from a list.
  3. The canary catches what it should, on made-up source.

What the canary can't see: a type or a time that isn't written at the call (`kind`,
`ok ? 'success' : 'error'`, `res.success ? 4000 : 7000`, a constant's name, 5e3 or
5 * 1000); a wrapper that builds its toast from something other than its own
arguments' names (an options object, a default in its parameter list, `...args`), or
kept as a method or an object's property; a wrapper's calls from another file (each
wrapper is read in the file that defines it, and two functions of one name there are
read as one); a call through .call / .apply; a toast raised from an inline handler or
from a string of HTML in a template's markup outside a <script>. A type or a time
that a wrapper writes itself is seen, at the wrapper's own line.

Base proof (03e6524b): the four default times came to 2000 each, and the canary named
the nine 5 s error toasts (duplicate_picker 1, inv_cmd 3, inv_quickswap 5).
"""
from __future__ import annotations

import bisect
import re
from collections import namedtuple

import pytest

from test_core1_return_ejectall_js import NODE, NODE_SKIP_REASON, run_js
from test_head_load_confirm_js import PRELUDE
from test_toolhead_types_one_list import _Source, frontend_sources

needs_node = pytest.mark.skipif(NODE is None, reason=NODE_SKIP_REASON)

LEAST_FOR_AN_ERROR = 7000

FIX = ("An error toast stays 7 s at least, so a person who isn't looking still reads it "
       "(CLAUDE.md, \"Activity Log + Toasts\"). Leave the time out (an error stays 7 s by "
       "itself) or name 7000 or more.")


# ---------------------------------------------------------------------------
# Reading the calls.
# ---------------------------------------------------------------------------

Toast = namedtuple("Toast", "file line callee kind time words")

_NAME = re.compile(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*\(")
_ON_WINDOW = re.compile(r"\bwindow\.(showToast)\s*\(")
_DEFINES = re.compile(
    r"(?:\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(([^()]*)\)\s*=>"
    r"|\bfunction\s+([A-Za-z_$][\w$]*)\s*\(([^()]*)\)\s*(?=\{))")
_LITERAL = re.compile(r"""(['"`])(\w+)\1\Z""")


class _Read:
    """One page script: its calls' arguments and its functions' ends, by a walk over the
    code that steps over every string, template, regex and comment (the toolhead canary's
    lexer finds those)."""

    def __init__(self, name, text, first_line=1):
        self.src = _Source(name, text, first_line)
        self.text = text
        # Tokens can nest (a string inside a template's ${...}): the walk steps over the
        # outermost one it meets, unless it starts inside one.
        self.starts = [t[1] for t in self.src.tokens]

    def _token_at(self, i):
        k = bisect.bisect_left(self.starts, i)
        ends = []
        while k < len(self.starts) and self.starts[k] == i:
            ends.append(self.src.tokens[k])
            k += 1
        return max(ends, key=lambda t: t[2]) if ends else None

    def args(self, at):
        """The argument texts of the call whose '(' is at `at`, its comments left out, or
        None when it never closes."""
        text, out, cur, depth, i, n = self.text, [], [], 0, at, len(self.text)
        while i < n:
            tok = self._token_at(i)
            if tok:
                if tok[0] != "comment":
                    cur.append(text[i:tok[2]])
                i = tok[2]
                continue
            c = text[i]
            if c in "([{":
                depth += 1
                if depth > 1:
                    cur.append(c)
            elif c in ")]}":
                depth -= 1
                if depth == 0:
                    last = "".join(cur).strip()
                    if last or out:
                        out.append(last)
                    return out
                cur.append(c)
            elif c == "," and depth == 1:
                out.append("".join(cur).strip())
                cur = []
            else:
                cur.append(c)
            i += 1
        return None

    def body_end(self, at):
        """Where the function whose body starts at `at` ends: its closing brace, or an
        arrow's expression up to its ';', ',' or the bracket around it."""
        text, i, depth, block, n = self.text, at, 0, None, len(self.text)
        while i < n:
            tok = self._token_at(i)
            if tok:
                block = False if block is None and tok[0] != "comment" else block
                i = tok[2]
                continue
            c = text[i]
            if block is None and not c.isspace():
                block = c == "{"
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
                if depth < 0 or (block and depth == 0 and c == "}"):
                    return i + 1
            elif c in ";," and depth == 0 and not block:
                return i
            i += 1
        return n


def _literal(text):
    m = _LITERAL.match(text or "")
    return m.group(2) if m else None


def toast_calls(name, text, first_line=1):
    """Every call that raises a toast in one page script, as Toast(file, line, callee,
    kind, time, words): `kind` is the type when it is written there ('info' when none is
    named), else the expression, `time` the time as written, or None for none. And the
    script's own wrappers of showToast, {name: (type's place, time's place)}."""
    if "showToast" not in text:
        return [], {}
    read = _Read(name, text, first_line)
    comments = [(s, e) for k, s, e in read.src.tokens if k == "comment"]
    c_starts = [s for s, _e in comments]

    def in_comment(pos):
        k = bisect.bisect_right(c_starts, pos) - 1
        return k >= 0 and pos < comments[k][1]

    # Every call once, by the name called.
    calls = {}
    for rx in (_NAME, _ON_WINDOW):
        for m in rx.finditer(text):
            if in_comment(m.start()) or re.search(r"\bfunction\s+\Z", text[max(0, m.start() - 12):m.start()]):
                continue
            calls.setdefault(m.group(1), []).append((m.start(), m.end() - 1))

    # A function that hands its own arguments on to showToast, or to such a function.
    wraps, known = {}, {"showToast": (1, 2, None, None, 0)}
    defines = []
    for m in _DEFINES.finditer(text):
        if in_comment(m.start()):
            continue
        params = [p.split("=")[0].strip() for p in (m.group(2) or m.group(4) or "").split(",")]
        defines.append((m.group(1) or m.group(3), params, m.end(), read.body_end(m.end())))
    for _round in range(3):
        for fn, params, start, end in defines:
            if fn in known:
                continue
            for callee, (type_at, time_at, _t, _d, says_at) in list(known.items()):
                for pos, paren in calls.get(callee, []):
                    if not start <= pos < end:
                        continue
                    a = read.args(paren) or []
                    kind = a[type_at] if type_at is not None and len(a) > type_at else None
                    time = a[time_at] if time_at is not None and len(a) > time_at else None
                    says = a[says_at] if len(a) > says_at else None
                    if kind in params or time in params:
                        known[fn] = wraps[fn] = (params.index(kind) if kind in params else None,
                                                 params.index(time) if time in params else None,
                                                 None if kind in params else kind,
                                                 None if time in params else time,
                                                 params.index(says) if says in params else 0)
    out = []
    for callee, (type_at, time_at, own_kind, own_time, says_at) in known.items():
        for pos, paren in calls.get(callee, []):
            a = read.args(paren)
            if a is None:
                continue
            kind = (a[type_at] if len(a) > type_at else None) if type_at is not None else own_kind
            time = (a[time_at] if len(a) > time_at else None) if time_at is not None else own_time
            out.append(Toast(name, read.src.line_of(pos), callee, _literal(kind) or kind or "info",
                             None if time in (None, "undefined") else time.replace("_", ""),
                             a[says_at] if len(a) > says_at else ""))
    return sorted(out, key=lambda t: t.line), {k: v[:2] for k, v in wraps.items()}


def short_error_toasts(name, text, first_line=1):
    """The error toasts of one script whose time is a plain number under 7000."""
    return [t for t in toast_calls(name, text, first_line)[0]
            if t.kind == "error" and t.time and re.fullmatch(r"\d+(\.\d+)?", t.time)
            and float(t.time) < LEAST_FOR_AN_ERROR]


# ---------------------------------------------------------------------------
# 1. The default, on the real showToast.
# ---------------------------------------------------------------------------

# The time each toast's own timer was set to, with the toast's words and type.
TIMED = r"""
const plain = globalThis.setTimeout;
const times = [];
globalThis.setTimeout = window.setTimeout = (fn, ms, ...rest) => {
    if (fn && fn.name === 'dismiss') { times.push(ms); return 0; }
    return plain(fn, ms, ...rest);
};
const said = (raise) => { raise(); return times.pop(); };
"""


@needs_node
def test_a_toast_with_no_time_stays_as_long_as_its_type_asks(tmp_path):
    """RED: 7 s for an error or a warning, 4 s for a success, an info and a type nobody
    named. On the base: 2 s each."""
    res = run_js(tmp_path, ["inv_core.js"], PRELUDE + TIMED + """
return {
    error: said(() => showToast('Network Error', 'error')),
    warning: said(() => showToast('Already in Buffer', 'warning')),
    success: said(() => showToast('Updated Spool #42', 'success')),
    info: said(() => showToast('No changes to save.', 'info')),
    none: said(() => showToast('Buffer Cleared')),
    madeUp: said(() => showToast('What is this', 'odd')),
    onWindow: said(() => window.showToast('Network Error', 'error')),
};
""")
    assert res.pop("unhandled") == []
    assert res == {"error": 7000, "warning": 7000, "success": 4000, "info": 4000, "none": 4000,
                   "madeUp": 4000, "onWindow": 7000}, res


@needs_node
def test_a_time_that_is_no_number_is_no_time(tmp_path):
    """RED: undefined (a wrapper that hands on a time it wasn't given), null, NaN and a
    string take the type's time. On the base a null, NaN or a string reached the timer, so
    the toast went at once."""
    res = run_js(tmp_path, ["inv_core.js"], PRELUDE + TIMED + """
return { got: [undefined, null, NaN, Infinity, 'soon'].map((t) => [
    said(() => showToast('Network Error', 'error', t)), said(() => showToast('Saved', 'success', t))]) };
""")
    assert res["got"] == [[7000, 4000]] * 5, res["got"]


@needs_node
def test_a_callers_own_time_wins(tmp_path):
    """A pin: a time a caller names is kept, shorter or longer than its type's."""
    res = run_js(tmp_path, ["inv_core.js"], PRELUDE + TIMED + """
return { shorter: said(() => showToast('Reset', 'info', 2500)), longer: said(() => showToast('Read this', 'error', 12000)),
         atOnce: said(() => showToast('Now', 'success', 0)) };
""")
    assert res.pop("unhandled") == []
    assert res == {"shorter": 2500, "longer": 12000, "atOnce": 0}, res


# ---------------------------------------------------------------------------
# 2. The canary, on the real files.
# ---------------------------------------------------------------------------

def test_no_error_toast_names_less_than_7_seconds():
    """RED: on the base, nine error toasts named 5 s."""
    short = [t for name, text, first in frontend_sources() for t in short_error_toasts(name, text, first)]
    listed = "\n".join(f"  {t.file}:{t.line}: {t.callee}({t.words[:80]}, 'error', {t.time})" for t in short)
    assert not short, f"{len(short)} error toast(s) go by in under 7 s:\n{listed}\n{FIX}"


def test_the_two_mode_notices_stay_4_seconds():
    """A pin: DROP MODE's and EJECT MODE's notices are warnings by their look alone. Nothing went
    wrong, the next scan comes at once, and the lit tile goes on saying it (Group 71.6)."""
    calls = [t for name, text, first in frontend_sources() for t in toast_calls(name, text, first)[0]]
    assert [(t.words, t.time) for t in calls if " MODE: " in t.words] == [
        ('"DROP MODE: Scan to delete"', "4000"), ('"EJECT MODE: Scan to remove spool"', "4000")]


def test_the_canary_reads_the_page():
    """It sees the calls it is for: hundreds of them, and the page's own wrappers of
    showToast. A reader that lost its way would pass everything."""
    calls, wraps = [], {}
    for name, text, first in frontend_sources():
        got, own = toast_calls(name, text, first)
        calls += got
        wraps.update({(name.rsplit("/", 1)[-1], fn): at for fn, at in own.items()})
    assert len(calls) > 400, len(calls)
    assert sum(1 for t in calls if t.kind == "error") > 100
    for name, fn, at in (("cancel_review.js", "toast", (1, 2)), ("cancel_review.js", "toastAndKeep", (2, 3)),
                         ("inv_details.js", "say", (1, 2)), ("inv_label_print.js", "toast", (1, 2)),
                         ("inv_cmd.js", "_auditSay", (1, None))):
        assert wraps.get((name, fn)) == at, (name, fn, wraps.get((name, fn)))


# ---------------------------------------------------------------------------
# 3. The canary, on made-up source.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("source, line", [
    ("showToast('No', 'error', 5000);", 1),
    ("window.showToast(\"No\", \"error\", 6999);", 1),
    ("showToast(`❌ ${a ? 'x, y' : `(${b})`} failed`, 'error', 2_000);", 1),
    ("showToast(\n    'Slot 9 (of 4), \"invalid\"',   // too short, 7000\n    'error',\n    3000\n);", 1),
    ("if (bad) window.showToast(words(a, [b, c]), 'error', 500)", 1),
    ("const toast = (m, t, ms) => { if (window.showToast) window.showToast(m, t, ms); };\ntoast('No', 'error', 4000);", 2),
    ("function toast(msg, type, dur) {\n    if (window.showToast) window.showToast(msg, type, dur);\n}\n"
     "function toastAndKeep(said, msg, type, dur) { toast(msg, type, dur); said.push(msg); }\n"
     "toastAndKeep(list, 'No', 'error', 4000);", 5),
    ("const no = (msg, ms) => showToast(msg, 'error', ms);\nno('No', 3000);", 2),
    ("const say = (m, kind) => { showToast(m, kind, 5000); };\nsay('No', 'error');", 2),
], ids=["plain", "on-window", "template", "over-lines", "nested", "wrapper", "wrapper-of-a-wrapper",
        "wrapper-type-its-own", "wrapper-time-its-own"])
def test_a_short_error_toast_is_caught(source, line):
    assert [t.line for t in short_error_toasts("made_up.js", source)] == [line]


@pytest.mark.parametrize("source", [
    "showToast('No', 'error');",
    "showToast('No', 'error', 7000);",
    "showToast('No', 'error', 12000);",
    "showToast('No', 'error', undefined);",
    "showToast('Fine', 'success', 2000);",
    "showToast('Careful', 'warning', 3500);",
    "showToast('No', ok ? 'success' : 'error', 5000);",
    "// showToast('No', 'error', 5000);\n/* showToast('No', 'error', 5000); */",
    "const s = \"showToast is a name\"; myShowToast('No', 'error', 5000); other.showToast2('No', 'error', 5000);",
    "const toast = (m, t, ms) => showToast(m, t, ms);\ntoast('Fine', 'success', 2000); toast('No', 'error');",
], ids=["no-time", "7s", "longer", "undefined", "success", "warning", "a-choice", "comments", "other-names", "wrapper"])
def test_a_toast_that_stays_long_enough_passes(source):
    assert short_error_toasts("made_up.js", source) == []
