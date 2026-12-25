"""No script on the page reads, while it loads, a name a later script defines
(Group 53.3, the load-order canary).

Why: the dashboard loads about forty classic scripts in a fixed order
(templates/dashboard.html, which includes templates/components/scripts.html at
the end of its body). A script that, WHILE IT LOADS, reads a window property or
a bare global that a LATER script defines gets `undefined`, so an
`if (window.X)` guard silently does nothing. Real precedent: shortcuts
registered at load before shortcuts_registry.js loaded were silently dropped
from the ? overlay, until the queueing shim at the top of scripts.html
(2026-08-05). Splitting the big modules is safe once this canary guards it.

How (node's `vm`: no browser, no container, so it runs under --offline):
  1. read_page_scripts() reads the page's real script order from the templates:
     dashboard.html with every {% include %} expanded in place, Jinja and HTML
     comments dropped, then every <script> in document order: a file under
     static/, a CDN library (stood in for by the globals it sets, CDN_GLOBALS),
     or an inline script with each {{ ... }} replaced by null. Each tag is
     read as the HTML tokenizer reads it once Jinja has rendered (a Jinja
     statement or expression in it is one unit, whatever '>' or quote it
     holds; a quote opens a value only right after '='), and a Jinja
     statement in a tag opens and closes blocks as anywhere. Along the way it
     builds the page's elements in document order (_Dom) and notes how many
     are parsed when each script runs: the stub answers document.body,
     getElementById and querySelector by that position, as a browser would.
  2. Pass 1 loads every script over a browser stub (STUB_JS) and records which
     script first defines each name: a new property of window (a function
     declaration, a var, a `window.X = ...`), or a new top-level const / let /
     class (those never land on window: V8 is asked which of the names the
     script's top-level declarations name, every declarator of each, resolve
     after the script that didn't before). Then it fires the DOMContentLoaded
     handlers and the load ones, as a browser does once every script has
     loaded, each event's handlers followed by the zero-delay timers they
     queued (one task runs every listener of an event, so such a timer runs
     once they all have): a name only a handler or such a timer defines is
     filed under one definer past the last script, "(DOMContentLoaded / load
     handlers)".
  3. Pass 2 loads them again in a fresh context where each of those names is
     first planted on window as an accessor that records who read it and
     returns undefined. The defining script's own definition replaces it (a
     const / let / class shadows it), so a read recorded while an EARLIER
     script runs is an early read. Pass 3 does the same with each script's
     zero-delay timers run only once the next script has loaded, as a browser
     may when that script was fetched ahead, so a read by the next script of
     a name only such a timer defines is recorded, and a throw only that
     order makes is a failure (the check of the review's fixes, K3: pass 2
     ran the timers early and held what they set from the next script,
     dropping it when that script set the name itself, so `X = X || {}` in
     both lost the timer's members, and a later script's correct call threw
     there, a red nothing could allow).
The stub runs only what runs at load: document.readyState is 'loading' while
the scripts run, fetch never answers, and of the events only DOMContentLoaded
and load fire, once, after every script (pass 1 only: passes 2 and 3 never fire
them, so a read inside a handler is never charged to anyone). Promise callbacks run
when each script ends, as at the browser's microtask checkpoint, and so do the
zero-delay timers it queued (setTimeout / setInterval with no delay or one
<= 0; an interval once; then up to two rounds of the ones they queue): while
the parser waits on the network for a later script (FCC sends every response
no-store) a browser runs them, so they count as that script's load. A name
only such a timer defines is filed after the next script (Group 68.10): a
script fetched ahead runs without that wait, so the timer may run only once
the next script has loaded. Longer timers, animation frames and idle
callbacks never fire. A throw in a handler
or a zero-delay timer is no load error (a browser would run it against the
page it then has), so it goes to the run's diagnostics, and what it defined
before it threw still counts; but every name it would set after the throw
goes unjudged, so on the page the diagnostics must be empty.

What it catches:
  - a script that throws while loading, a DOM error included (document.body
    read in a <head> script, an element looked up, by id or by a selector,
    before the parser reached it);
  - a load-time read (window.X, a bare X, typeof X) of a name a later script
    defines, in a script's top-level code, anything that code calls, or a
    zero-delay timer it queues (wrapping an early read in setTimeout(..., 0) is
    no fix);
  - the same read of a name only a DOMContentLoaded or load handler defines,
    or a zero-delay timer one queues (a provider moved into one: those run
    once every script has loaded);
  - the same read of a name only a zero-delay timer a script queued at load
    defines, by that script itself (the timer runs after it) or by the next
    script (a browser may run the timer only once that one has loaded too);
    the next script's own zero-delay timers run after it, so theirs is no
    early read;
  - a DOMContentLoaded / load handler or a zero-delay timer on the page that
    throws against the stub (most often a browser API the stub lacks), since
    every name it would set after the throwing line would go unjudged;
  - a load-time window.X read of a name that is only a top-level const / let /
    class (never on window, so always undefined), a script's read of one it
    declares itself included;
  - a script's load-time window.X read of a name it declares itself, made
    before a later script sets window.X: a script-scope alias (`const { X } =
    window;` or `const X = window.X;`, read while that declaration runs: the
    alias is undefined when it is taken) or any other such read (the bare X
    holds the script's own value, or an alias a later top-level assignment
    took), each worded for what it is;
  - a file under static/js that the page doesn't load, or loads twice, and a
    page script missing from disk (a module split that forgets scripts.html);
  - template constructs it can't model (a <script> inside {% if %} / {% for %},
    a block opened inside a tag included, Jinja control flow in an inline
    script or in a <script>'s tag, an {% include %} inside a tag, an async /
    defer / module script, a CDN library it doesn't know, a Jinja tag inside
    an HTML comment (the end check of Group 68, B8) or inside any other span
    it skips, an inert element's content or a data block's body, and a
    comment or an inert element a template leaves open at its end (the check
    of the end check's fixes, N11)), which fail loudly with "teach the canary".

What it can't see:
  - code paths the stub's DOM doesn't take. It holds the templates' elements
    by position, and what scripts build and put in: a query finds an element
    a script made (createElement, innerHTML, insertAdjacentHTML, cloneNode,
    a fragment's children) once it is in the page, or under the element
    queried, a dummy included (Group 68.10: queries found only the
    templates' elements, and innerHTML built nothing). A script's HTML is
    read as the HTML tokenizer reads its tags (Group 68's review, E5: a
    repeated attribute's first value; a quote opens a value only right
    after its '='; a void element closes itself, and /> only in an <svg>
    or <math>; `</ x>` is a comment; the text of a <script>, <style>,
    <textarea>, <title>, <noscript>, <iframe>, <xmp>, <noembed> or
    <noframes> is skipped; a <template>'s elements are its content, outside
    the page; and since the check of its fixes, K5: a comment ends at -->
    or --!>, and <!--> or <!---> at once; a numeric character reference is
    read with or without its ';', 0, a surrogate or one past U+10FFFF as
    U+FFFD and 128 to 159 by the Windows-1252 table; <image> is an <img>;
    <plaintext> holds the rest as text; an <svg>'s <foreignObject>, <desc>
    or <title>, and MathML's text elements, hold HTML again), except that a
    named character reference outside a short list, or one written without
    its ';' (a browser reads &amp and &copy there), stays as written; and
    its tags nest as written: no implied end tags or elements (a <tr>
    written in a <table> gets no <tbody>; a <tr> or <td> outside a table, or
    a <form> inside a <form>, is built where a browser drops it; an element
    a browser moves out of an <svg> (a <div>) or out of a <table> (foster
    parenting) stays where it is written; and an end tag a browser makes an
    element of, </br> or a </p> with no <p> open, builds none). innerHTML
    reads back what the element holds now, its own text first (E4: it gave
    back the last string set, so += dropped children or brought old ones
    back). An element put before one of the templates' own children goes
    right before them all, and one put after one right after them all, in
    its order (E3: after them all, in reverse order). An id the templates don't have,
    that no script put in the page, still gets a dummy element, as does one
    whose every element a script took out (code the stub never runs, such as
    a fetch answer, may build it), and a query under that dummy finds only
    what a script put in it (a null there is the stub's, not the page's). A
    selector it can't read exactly (a
    pseudo-class, :scope, + or ~) is judged by its subjects (each part's last
    compound, its pseudo-classes left out): if nothing in reach matches
    those, the answer is null, as in a browser; otherwise querySelector and
    closest answer a dummy element, querySelectorAll an empty list and
    matches false, so a throw a browser would raise there (no element passes
    the pseudo-class, or the selector isn't valid at all) goes unseen, while
    indexing that empty list, or a query under the dummy, can still throw
    where a browser wouldn't (the stub's limit, said so in the failure). An
    element's text is empty unless a script set it (textContent, innerText),
    and the text in a script's HTML is dropped; inline style is always
    empty; the templates' elements nest
    as their tags are written (no implied end tags), and one inside a Jinja
    block counts as there, as does an attribute (its value's Jinja taken
    out);
  - code paths of another window or visitor: matchMedia answers as the
    stub's 1600 x 1300 desktop window (width, height, orientation, a fine
    pointer with hover; any other feature never matches), and storage starts
    empty, as on a first visit;
  - reads inside handlers (a click, DOMContentLoaded, load): those run at
    call time, after every script has loaded, which is where this canary
    asks a read to move. That includes a DOMContentLoaded or load handler's
    read of a name a later handler defines (they run in the order added);
  - reads in a timer with a delay, an animation frame, an idle callback or a
    fetch callback queued at load. A browser may run those between scripts
    too (a fetch that answers while the parser waits for a later script), so
    one is no fix for an early read either, but the canary never runs them;
    nor does it run them for a handler, so a name only one of those defines
    (a provider moved into `setTimeout(..., 100)`) is never defined, and a
    load-time read of it goes unjudged;
  - a name a zero-delay timer defines counts as defined once the next script
    has loaded, though with several scripts fetched ahead a browser may run
    more of them before the timer; a script's read of it in another of its
    own zero-delay timers counts as its own read, whichever timer was queued
    first; and a DOMContentLoaded handler's zero-delay timers run before the
    load handlers, though a browser may fire load first;
  - a load-time use of a top-level `var X = window.X;` alias of a later
    script's name. A top-level var IS the window property, so the later
    script's assignment reaches it and a use at call time works; only a use
    while loading gets undefined, and the alias's own read counts as the
    script reading its own name;
  - a top-level const / let declarator the declaration scan misreads (the
    comment above DRIVER_JS's MAX_DECLARATION_TOKENS says where it can go
    wrong: a regular expression taken for a division, a line break read as
    the statement's end, a declaration past MAX_DECLARATION_TOKENS, a
    non-ASCII name). Where it misreads a statement's end, a script's own
    window.X read of a name it declares may be worded as an alias when it
    isn't one, or the other way round (it is reported either way);
  - properties of shared objects: an initialisation such as `state.X = ...`
    moved to a later file while an earlier one reads state.X at load is not
    seen (only names on window and top-level declarations are planted);
  - an `'X' in window` / hasOwnProperty / getOwnPropertyDescriptor check of a
    name passes 2 and 3 planted: the accessor is there, so the check says "present"
    before the defining script has run. The check itself records nothing; a
    read of X the code then makes is reported, although a browser would have
    skipped it (FCC has no such check today).

When it fails:
  - an early read: move the read into a function that runs later (on
    DOMContentLoaded, or in a handler such as a click; a zero-delay timer is
    no fix), or load the defining script earlier in scripts.html. A name a
    handler defines: define it while its script loads, outside the handler.
    A window.X read of a name the script declares itself says what fits it
    (loading the setter earlier throws if the setter reads the script's own
    X).
    A deliberate, harmless early read (a guard meant to find nothing at load
    and retried later) goes in ALLOWED_EARLY_READS as (reader script, name):
    the reason, named as the failure names them. The list starts empty, an
    entry needs a reason, and an entry no longer read early fails too.
  - a throw: either a gap in the stub (a browser feature STUB_JS lacks: add a
    plain stand-in that does nothing, never one for an FCC name) or a real
    load-time error (it would throw in a browser too: fix the script). A DOM
    one (document.body in a <head> script, an element looked up by a script
    above it) is real: look the element up later, on DOMContentLoaded, or
    move the <script> below it. A null from a query of an element only code
    the stub never runs would build (a fetch answer, a delayed timer), of
    anything under a dummy no script filled, or of HTML the stub's reader
    builds otherwise than a browser, is the stub's limit: teach STUB_JS to
    build it.
  - a throw in a DOMContentLoaded / load handler or a zero-delay timer: the
    same causes (add the stand-in; for a null the stub's DOM answers where a
    browser's wouldn't, teach STUB_JS to build what is missing; or fix the
    code). Until it runs to its end, every name it sets after the throwing
    line goes unjudged.
  - a CDN library it doesn't know: add a part of its URL to CDN_GLOBALS with
    every global the real bundle sets on window (its UMD line,
    `global.X = factory()`, or a top-level var), and a stand-in for each to
    STUB_JS's cdnStandIns.

Needs node on PATH for every check that loads the page. Without it those
skip, saying the load-order canary's node checks did NOT run, while its
pure-Python checks still run (the template reader's, every static/js file
loaded exactly once, every assertion message a string: Group 68.10, when a
module-wide skipif skipped them too); and the run's warnings summary carries
one PytestWarning naming every node-vm file (test_core1_return_ejectall_js.py's
node check, imported here). FCC_REQUIRE_NODE=1 makes a missing node a
collection error instead.
"""
from __future__ import annotations

import ast
import json
import pprint
import re
import subprocess
from collections import Counter
from pathlib import Path

import pytest

# Its import does the node check once for every node-vm file: without node it
# warns (a PytestWarning in the run's summary), and FCC_REQUIRE_NODE=1 makes a
# missing node a collection error.
from test_core1_return_ejectall_js import NODE

# No module-wide skip: the checks that need no node (the template reader's, the
# page's file list, the assertion messages) run without it. The node driver
# skips the test that reaches it (_run_driver).
NODE_SKIP = (
    "node is not on PATH: the load-order canary's node checks (test_load_order_canary_js.py) did NOT run, so "
    "a script that reads while it loads a name a later script defines would go unseen. Its pure-Python checks "
    "of the page's scripts still ran. Install Node.js (see CLAUDE.md Testing), or set FCC_REQUIRE_NODE=1 to "
    "fail instead of skipping.")

HUB = Path(__file__).resolve().parent.parent
TEMPLATES = HUB / "templates"
STATIC = HUB / "static"
ENTRY = "dashboard.html"
SCRIPTS_HTML = "templates/components/scripts.html"
RESULT_MARK = "__FCC_LOAD_ORDER__"
# The definer of a name only a DOMContentLoaded or load handler defines: those
# run once every script has loaded, so it counts as defined after the last one.
HANDLERS = "(DOMContentLoaded / load handlers)"

# Every CDN library the page loads, by a part of its URL, with every global the
# real bundle sets on window (read from the bundles themselves, 2026-11-09;
# SweetAlert2's again from the pinned 11.26.26 file, 2026-12-08, Group 68.10).
# FCC reads only bootstrap, Swal and QRCode; the rest are listed so an early
# read of them would be seen too. Each needs a stand-in in STUB_JS's
# cdnStandIns. A new version of a library is read again here when it is pinned.
CDN_GLOBALS = {
    # UMD: (globalThis).bootstrap = factory(). Popper is bundled inside it, not a global.
    "bootstrap.bundle": ("bootstrap",),
    # UMD (sweetalert2@11.26.26/dist/sweetalert2.all.min.js): (globalThis).Sweetalert2 =
    # factory(), then this.swal = this.sweetAlert = this.Swal = this.SweetAlert = this.Sweetalert2.
    "sweetalert2": ("Sweetalert2", "Swal", "SweetAlert", "swal", "sweetAlert"),
    # `var QRCode;` at the top of qrcode.min.js; the rest is inside its IIFE.
    "qrcodejs": ("QRCode",),
}

# (reader script, name) -> why that early read is safe, both named as the
# failure names them ("js/modules/inv_cmd.js", "templates/components/
# scripts.html:103 (inline)"). Starts empty: an entry is an early read someone
# looked at and judged harmless (a guard meant to find nothing at load that is
# tried again later), never a way to quiet a read nobody understood.
ALLOWED_EARLY_READS: dict = {}

# Browser names the stub provides that a page script replaces on purpose
# (window.onerror = ..., a wrapped fetch), each with why. Starts empty.
STUB_NAMES_THE_PAGE_SETS: dict = {}

_TEACH = "teach the canary"


class CanaryCannotRead(Exception):
    """The templates hold something read_page_scripts can't model."""


# ---------------------------------------------------------------------------
# The page's scripts, in order, read from the templates
# ---------------------------------------------------------------------------

_JINJA_COMMENT = re.compile(r"\{#.*?#\}", re.S)
_JINJA_STATEMENT = re.compile(r"\{%[-+]?\s*([A-Za-z_]\w*)(.*?)[-+]?%\}", re.S)  # {%- / {%+ trim marks too
_JINJA_EXPRESSION = re.compile(r"\{\{.*?\}\}", re.S)
_INCLUDE_TARGET = re.compile(r"""\s*(['"])([^'"]+)\1""")
# A <script> inside these never runs at load: a <template>'s content is inert,
# and the others hold raw text.
_INERT = ("template", "textarea", "style", "title", "noscript")
# A comment, a Jinja statement or expression, or a tag's start ("<", an
# optional "/", a name).
_TOKEN = re.compile(r"<!--|\{%|\{\{|<(/?)([A-Za-z][^\s/>]*)", re.I)
_SCRIPT_CLOSE = re.compile(r"</script\s*>", re.I)
_JINJA_CLOSE = {"{%": "%}", "{{": "}}", "{#": "#}"}
_JINJA_OPEN = tuple(_JINJA_CLOSE)
_SPACE = " \t\n\f\r"
_STATIC_SRC = re.compile(
    r"""\{\{\s*url_for\(\s*['"]static['"]\s*,\s*filename\s*=\s*['"]([^'"]+)['"]\s*\)\s*\}\}(?:\?\S*)?""")
_JS_TYPES = {"text/javascript", "application/javascript", "application/x-javascript",
             "text/ecmascript", "application/ecmascript", "text/jscript"}
# Jinja statements that open a block closed by an {% end... %}.
_BLOCKS = {"if", "for", "block", "macro", "call", "filter", "with", "autoescape", "raw", "trans"}


def _blank(text: str) -> str:
    """Spaces for all but line breaks, so lines and columns stay where they were."""
    return re.sub(r"[^\n]", " ", text)


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track",
         "wbr"}
_HEAD_ONLY = {"base", "link", "meta", "noscript", "style", "template", "title"}
# '/>' closes an element only in these (and the elements themselves), as a browser reads it...
_FOREIGN = {"svg", "math"}
# ...but not inside one of these in an <svg> or a <math>, where tags are HTML again.
_INTEGRATION = {"foreignobject", "desc", "title", "mi", "mo", "mn", "ms", "mtext", "annotation-xml"}


def _comment_end(text: str, start: int) -> int:
    """Where a comment that opened just before `start` ends, as the HTML tokenizer reads
    it: past its '-->' or '--!>', and at once for '<!-->' and '<!--->' (the check of the
    review's fixes, K5); -1 when it has no end in this template."""
    if text.startswith(">", start):
        return start + 1
    if text.startswith("->", start):
        return start + 2
    ends = [(at, len(mark)) for mark in ("-->", "--!>") for at in (text.find(mark, start),) if at >= 0]
    if not ends:
        return -1   # no end in this template (N11)
    at, size = min(ends)
    return at + size


class _Dom:
    """The page's elements as the browser's parser builds them, in document
    order, for the stub's DOM by position: spec["elements"] holds each one's
    tag, attributes ({{ ... }} in a value read as '') and parent's index.

    Simplified: tags nest as written (the templates close what they open, and
    an implied end tag, such as an unclosed <p>'s, isn't modelled); <html>,
    <head> and <body> are implied where the page leaves them out (only a tag
    opens the <body>, not text); a <script>'s own element is left out, and so
    is what a <template>, <textarea>, <style>, <title> or <noscript> holds;
    an element inside a Jinja block counts once, as written. '/>' closes an
    element only in an <svg> or a <math> (not in their <foreignObject>,
    <desc>, <title> or text elements, where tags are HTML again): a browser
    ignores it on an HTML element, so `<div id="a"/>` holds what follows it
    (the check of the review's fixes, K5, the rule E5 gave the stub's own
    reader)."""

    def __init__(self):
        self.spec = {"elements": [], "html": -1, "head": -1, "body": -1}
        self.open: list = []  # the open elements' indices, innermost last
        self.head_done = False

    def _add(self, tag: str, attrs: dict, parent: int) -> int:
        self.spec["elements"].append({"tag": tag, "attrs": attrs, "parent": parent})
        return len(self.spec["elements"]) - 1

    def _html(self, attrs=None) -> None:
        if self.spec["html"] < 0:
            self.spec["html"] = self._add("html", attrs or {}, -1)
            self.open = [self.spec["html"]]

    def _head(self, attrs=None) -> None:
        self._html()
        if self.spec["head"] < 0:
            self.spec["head"] = self._add("head", attrs or {}, self.spec["html"])
            self.open = [self.spec["html"], self.spec["head"]]

    def _body(self, attrs=None) -> None:
        if self.spec["body"] < 0:
            self._head()
            self.head_done = True
            self.spec["body"] = self._add("body", attrs or {}, self.spec["html"])
            self.open = [self.spec["html"], self.spec["body"]]

    def _in_foreign(self) -> bool:
        """Is the open element an <svg>'s or a <math>'s, outside an integration point?"""
        tags = [self.spec["elements"][j]["tag"] for j in self.open]
        for k in range(len(tags) - 1, -1, -1):
            if tags[k] in _FOREIGN:
                return True
            if tags[k] in _INTEGRATION and any(t in _FOREIGN for t in tags[:k]):
                return False
        return False

    def start(self, tag: str, attrs: dict, inert: bool, slash: bool = False) -> None:
        if tag == "html":
            self._html(attrs)
        elif tag == "head":
            if self.spec["body"] < 0:
                self._head(attrs)
        elif tag == "body":
            self._body(attrs)
        else:
            if self.spec["body"] < 0:
                if tag not in _HEAD_ONLY:
                    self._body()  # content: the <body> starts here
                else:
                    self._head()
                    if self.head_done:  # after </head>, the parser puts it back in <head>
                        self._add(tag, attrs, self.spec["head"])
                        return
            foreign = tag in _FOREIGN or self._in_foreign()
            k = self._add(tag, attrs, self.open[-1])
            if not (inert or tag in _VOID or (slash and foreign)):
                self.open.append(k)

    def end(self, tag: str) -> None:
        if tag == "head":
            if self.spec["head"] in self.open:
                del self.open[self.open.index(self.spec["head"]):]
            self.head_done = True
        elif tag not in ("html", "body"):
            for j in range(len(self.open) - 1, 0, -1):
                if self.spec["elements"][self.open[j]]["tag"] == tag:
                    del self.open[j:]
                    return

    def script_here(self) -> int:
        """How many elements are parsed when a <script> at this point runs."""
        if self.spec["head"] < 0:
            self._head()  # a script before any tag goes into an implied <head>
        return len(self.spec["elements"])


def _jinja_end(text: str, i: int) -> int:
    """Just past the Jinja statement, expression or comment that starts at i,
    or -1 if it never closes."""
    j = text.find(_JINJA_CLOSE[text[i:i + 2]], i + 2)
    return -1 if j < 0 else j + 2


def _scan_tag(text: str, i: int):
    """A tag's attributes, from i (just past its name) to the '>' that ends it,
    read as the HTML tokenizer reads them once Jinja has rendered: a Jinja
    statement, expression or comment is one unit wherever it sits (a '>' or a
    quote in it is Jinja's, and one where a name would start is no
    attribute); a quote opens a quoted value only right after '=' (spaces
    around the '=' allowed), and anywhere else is a plain character
    (alt=Derek's). Returns (just past the '>', [(name, value or None)] with
    their Jinja as written, the spans of the Jinja statements in the tag,
    whether a '/' ended it), or None if the tag never ends."""
    n = len(text)
    attrs: list = []
    statements: list = []
    slash = False

    def past_jinja(j: int) -> int:
        end = _jinja_end(text, j)
        if end >= 0 and text[j + 1] == "%":
            statements.append((j, end))
        return end

    def run(j: int, stop: str) -> int:  # past a name or an unquoted value: up to a space or a character in stop
        while 0 <= j < n and text[j] not in _SPACE and text[j] not in stop:
            j = past_jinja(j) if text.startswith(_JINJA_OPEN, j) else j + 1
        return j

    while i < n:
        c = text[i]
        if text.startswith(_JINJA_OPEN, i):
            i, slash = past_jinja(i), False
            if i < 0:
                return None
            continue
        if c in _SPACE or c == "/":  # a '/' right before the '>' (an <svg>'s <path />; _Dom.start)
            i, slash = i + 1, c == "/"
            continue
        if c == ">":
            return i + 1, attrs, statements, slash
        slash = False
        start, i = i, run(i + 1, "/>=")  # its first character is the name's, even an '=' or a quote
        if i < 0:
            return None
        name, value = text[start:i], None
        j = i
        while j < n and text[j] in _SPACE:
            j += 1
        if j < n and text[j] == "=":
            j += 1
            while j < n and text[j] in _SPACE:
                j += 1
            if j < n and text[j] in "\"'":
                quote, j = text[j], j + 1
                k = j
                while k < n and text[k] != quote:
                    k = past_jinja(k) if text.startswith(_JINJA_OPEN, k) else k + 1
                    if k < 0:
                        return None
                if k >= n:
                    return None
                value, i = text[j:k], k + 1
            else:
                k = run(j, ">")
                if k < 0:
                    return None
                value, i = text[j:k], k
        attrs.append((name, value))
    return None


def _attr_dict(attrs: list) -> dict:
    """A tag's attributes by lower-cased name, the first of a repeated one
    winning, as in a browser; a value with its Jinja as written."""
    out: dict = {}
    for name, value in attrs:
        out.setdefault(name.lower(), value)
    return out


def _dom_attributes(attrs: list) -> dict:
    """For the DOM: each value with its Jinja taken out ({{ ... }} and every
    {% ... %} statement; the text inside a Jinja block counts as written)."""
    return {name: _JINJA_STATEMENT.sub("", _JINJA_EXPRESSION.sub("", value)) if value else ""
            for name, value in _attr_dict(attrs).items()}


def read_page_scripts(templates: Path = TEMPLATES, static: Path = STATIC, entry: str = ENTRY) -> list:
    """The page's <script>s in the order the browser runs them.

    Each is a dict: kind ("file", "cdn" or "inline"), name (how failures name
    it: "js/modules/inv_core.js", a CDN URL, "templates/components/
    scripts.html:18 (inline)"), where (the template line of its tag), and per
    kind file / globals / code, plus the filename and line offsets node gives
    its stack frames; dom (the page's elements, _Dom.spec, one dict all the
    scripts share) and dom_at (how many of them are parsed when it runs).
    Raises CanaryCannotRead on anything it can't model.
    """
    scripts: list = []
    _read_template(templates, static, entry, scripts, inside=None, chain=(), dom=_Dom())
    return scripts


def _read_template(templates: Path, static: Path, rel: str, scripts: list, inside, chain: tuple, dom: _Dom) -> None:
    if rel in chain:
        raise CanaryCannotRead(f"templates/{rel} includes itself: {' -> '.join(chain + (rel,))}.")
    path = templates / rel
    if not path.is_file():
        by = f"templates/{chain[-1]}" if chain else "the page"
        raise CanaryCannotRead(f"{by} includes templates/{rel}, which is not on disk.")
    text = _JINJA_COMMENT.sub(lambda m: _blank(m.group(0)), path.read_text(encoding="utf-8"))
    here = f"templates/{rel}"
    blocks: list = []  # the Jinja blocks open at this point: (statement, line)

    def in_tag(statements: list, tag: str, line: int) -> None:
        """A Jinja statement inside a tag opens and closes blocks as anywhere
        else (an {% if %} opened in a tag may close after a <script>)."""
        for start, _ in statements:
            st = _JINJA_STATEMENT.match(text, start)
            at = _line(text, start)
            if not st:
                raise CanaryCannotRead(f"{here}:{at}: a {{% the canary can't read, inside the <{tag}> tag.")
            keyword, args = st.group(1), st.group(2)
            if keyword in ("include", "extends"):
                raise CanaryCannotRead(
                    f"{here}:{at}: {st.group(0)!r} sits inside the <{tag}> tag at {here}:{line}, so the page's "
                    f"markup there depends on what it puts in; {_TEACH} (read_page_scripts) how to read it.")
            if keyword.startswith("end"):
                if blocks:
                    blocks.pop()
            elif keyword in _BLOCKS or (keyword == "set" and "=" not in args):
                blocks.append((keyword, at))

    pos = 0
    while True:
        m = _TOKEN.search(text, pos)
        if not m:
            return
        line = _line(text, m.start())
        if m.group(0) == "<!--":
            end = _comment_end(text, m.end())
            if end < 0:
                raise CanaryCannotRead(
                    f"{here}:{line}: this HTML comment has no end in {here}, so in the page it runs on into "
                    f"what follows the template (in whatever includes it), hiding what the canary reads "
                    f"there (the check of the end check's fixes, N11); end it in {here}, or {_TEACH} "
                    f"(read_page_scripts) how to read it.")
            jinja = text.find("{%", m.end(), end)
            if jinja >= 0:
                # The end check of Group 68 (B8): Jinja knows nothing of HTML comments.
                raise CanaryCannotRead(
                    f"{here}:{_line(text, jinja)}: a {{% sits inside an HTML comment (from {here}:{line}), "
                    f"which Jinja runs all the same: an {{% if %}} or {{% for %}} opened there still decides "
                    f"what the page holds, and an included template's own comment can end this one; write "
                    f"the Jinja tag outside the comment, or {_TEACH} (read_page_scripts) how to read it.")
            pos = end
            continue
        if m.group(0) == "{%":
            st = _JINJA_STATEMENT.match(text, m.start())
            if not st:
                raise CanaryCannotRead(f"{here}:{line}: a {{% with no %}}.")
            pos = st.end()
            keyword, args = st.group(1), st.group(2)
            if keyword == "include":
                target = _INCLUDE_TARGET.match(args)
                if not target:
                    raise CanaryCannotRead(
                        f"{here}:{line}: {st.group(0)!r} names its template in a way the canary can't read; "
                        f"{_TEACH} (read_page_scripts) how to find it.")
                opened = inside or (f"{{% {blocks[-1][0]} %}} at {here}:{blocks[-1][1]}" if blocks else None)
                _read_template(templates, static, target.group(2), scripts, opened, chain + (rel,), dom)
            elif keyword == "extends":
                raise CanaryCannotRead(
                    f"{here}:{line}: {{% extends %}} puts this template's blocks into another one; "
                    f"{_TEACH} (read_page_scripts) how the page is put together.")
            elif keyword.startswith("end"):
                if blocks:
                    blocks.pop()
            elif keyword in _BLOCKS or (keyword == "set" and "=" not in args):
                blocks.append((keyword, line))
            continue
        if m.group(0) == "{{":  # an expression outside a tag is text, whatever it holds
            end = _jinja_end(text, m.start())
            if end < 0:
                raise CanaryCannotRead(f"{here}:{line}: a {{{{ with no }}}}.")
            pos = end
            continue
        closing, tag = m.group(1), m.group(2).lower()
        scanned = _scan_tag(text, m.end())
        if tag != "script" or closing:
            if not scanned:  # a '<' that opens no tag: no '>' ends it
                pos = m.end()
                continue
            pos, tag_attrs, statements, slash = scanned
            in_tag(statements, tag, line)
            if closing:
                dom.end(tag)
                continue
            dom.start(tag, _dom_attributes(tag_attrs), tag in _INERT, slash)
            if tag in _INERT:
                content_at = pos
                pos = _skip_element(text, m.start(), tag)
                if pos < 0:
                    raise CanaryCannotRead(
                        f"{here}:{line}: this <{tag}> has no </{tag}> in {here}, so in the page its content "
                        f"runs on into what follows the template (in whatever includes it), which the "
                        f"canary reads as live (the check of the end check's fixes, N11); close it in "
                        f"{here}, or {_TEACH} (read_page_scripts) how to read it.")
                _no_skipped_jinja(text, content_at, pos, here, line, f"a <{tag}>")
            continue
        closed_tag = _SCRIPT_CLOSE.search(text, scanned[0]) if scanned else None
        if not closed_tag:
            raise CanaryCannotRead(f"{here}:{line}: a <script> with no </script>.")
        opened_end, script_attrs, statements, _ = scanned
        pos = closed_tag.end()
        where = f"{here}:{line}"
        condition = inside or (f"{{% {blocks[-1][0]} %}} at {here}:{blocks[-1][1]}" if blocks else None)
        if condition:
            raise CanaryCannotRead(
                f"{where}: this <script> sits inside {condition}, so whether (and how often) it loads depends on "
                f"the template's data, while the canary reads the page as one fixed list. Move the <script> out "
                f"of the block, or {_TEACH} (read_page_scripts) how to read it.")
        if statements:
            raise CanaryCannotRead(
                f"{where}: this <script>'s tag holds Jinja control flow ({{% ... %}}), so its attributes (its "
                f"src, a defer) depend on the template's data. Move the logic out of the tag, or {_TEACH} "
                f"(read_page_scripts) how to read it.")
        attrs = _attr_dict(script_attrs)
        for flag in ("async", "defer", "nomodule"):
            if flag in attrs:
                raise CanaryCannotRead(
                    f"{where}: a <script {flag}> doesn't run in the page's order; "
                    f"{_TEACH} (read_page_scripts) when it runs.")
        kind = (attrs.get("type") or "").strip().lower()
        if kind == "module":
            raise CanaryCannotRead(
                f'{where}: a <script type="module"> runs once the page is parsed, in a scope of its own; '
                f"{_TEACH} (read_page_scripts) how to load it.")
        if kind and kind not in _JS_TYPES:
            # a data block (type="application/json" and the like): never run
            _no_skipped_jinja(text, opened_end, closed_tag.start(), here, line,
                              f'a data block (<script type="{kind}">)')
            continue
        parsed = {"dom": dom.spec, "dom_at": dom.script_here()}
        if "src" in attrs:
            scripts.append(dict(_src_script((attrs["src"] or "").strip(), static, where), **parsed))
            continue
        body = text[opened_end:closed_tag.start()]
        if "{%" in body:
            raise CanaryCannotRead(
                f"{where}: this inline script holds Jinja control flow ({{% ... %}}), so its code depends on the "
                f"template's data. Move the logic out of the script, or {_TEACH} (read_page_scripts) how to "
                f"read it.")
        # A value from the server becomes null; its line breaks stay, so the
        # script's lines are still the template's.
        code = _JINJA_EXPRESSION.sub(lambda e: "null" + "\n" * e.group(0).count("\n"), body)
        script_id = attrs.get("id")
        scripts.append({
            "kind": "inline",
            "name": f"{where} (inline{' #' + script_id if script_id else ''})",
            "where": where,
            "code": code,
            "filename": here,
            "lineOffset": _line(text, opened_end) - 1,
            "columnOffset": opened_end - (text.rfind("\n", 0, opened_end) + 1),
            **parsed,
        })


def _no_skipped_jinja(text: str, start: int, end: int, here: str, line: int, what: str) -> None:
    """Refuse a {% between `start` and `end`, a span the reader skips (`what`, opened at `line`).

    The check of the end check's fixes (N11): Jinja knows nothing of HTML, so an {% if %} or
    {% for %} opened in an inert element's content or a data block's body still decides what
    the page holds, and an included template can end the element early. (A comment's: B8.)"""
    jinja = text.find("{%", start, end)
    if jinja >= 0:
        raise CanaryCannotRead(
            f"{here}:{_line(text, jinja)}: a {{% sits inside {what} (from {here}:{line}), whose content the "
            f"canary skips, while Jinja runs it all the same: an {{% if %}} or {{% for %}} opened there "
            f"still decides what the page holds, and an included template can end it early; write the "
            f"Jinja tag outside it, or {_TEACH} (read_page_scripts) how to read it.")


def _skip_element(text: str, start: int, tag: str) -> int:
    """The end of an element whose content never runs as script (nested <template>s too);
    -1 when it has no end in this template."""
    pattern = re.compile(r"<(/?)" + tag + r"\b[^>]*>", re.I)
    depth = 0
    for m in pattern.finditer(text, start):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.end()
    return -1   # no end in this template (N11)


def _src_script(src: str, static: Path, where: str) -> dict:
    local = _STATIC_SRC.fullmatch(src)
    if local or (src.startswith("/static/") and "{" not in src):
        name = local.group(1) if local else src.split("?", 1)[0][len("/static/"):]
        return {"kind": "file", "name": name, "where": where, "file": str(static / name), "filename": name}
    if src.startswith(("http://", "https://", "//")) and "{" not in src:
        known = [part for part in CDN_GLOBALS if part in src]
        if len(known) == 1:
            return {"kind": "cdn", "name": src, "where": where, "globals": list(CDN_GLOBALS[known[0]]),
                    "filename": src}
        raise CanaryCannotRead(
            f'{where}: <script src="{src}"> is a CDN library the canary doesn\'t know ({_TEACH} what it '
            f"defines): add a part of its URL to CDN_GLOBALS in this file with every global the real bundle "
            f"sets on window (its UMD line, `global.X = factory()`, or a top-level var), and a stand-in for "
            f"each to STUB_JS's cdnStandIns." + (f" It matches more than one entry ({known}): make the parts "
                                                 f"distinct." if known else ""))
    raise CanaryCannotRead(
        f'{where}: <script src="{src}">: the canary reads a local src only as {{{{ url_for(\'static\', '
        f"filename='...') }}}} or /static/...; {_TEACH} (read_page_scripts) where this one points.")


def _index(scripts: list, name: str) -> int:
    for i, s in enumerate(scripts):
        if s["name"] == name:
            return i
    raise AssertionError(f"the page has no script named {name!r} any more: point this proof at one it loads")


def _pinned(name: str, today: str) -> str:
    """What a proof that names today's home of an FCC name says when it fails."""
    return (f"This proof names where {name} is defined today ({today}). If a module split moved it, point the "
            f"proof at the file that defines it now (or, if nothing does, at another name a later script defines).")


def _pinned_readers(name: str, readers) -> str:
    """What a proof that names today's load-time readers of a name says when it fails."""
    return (f"This proof names the scripts that read {name} while they load today ({', '.join(readers)}). If a "
            f"module split moved those reads, point the proof at the scripts that read it while they load now.")


def _msg(*parts) -> str:
    """An assertion message made of parts, one a line: a string as it is,
    anything else pretty-printed whole. pytest shows a message that isn't a
    string through saferepr, which cuts it at 240 characters, so a tuple
    message lost what the run found, and a list or a dict message most of
    itself (Group 68.10). test_every_assertion_message_here_is_a_string keeps
    every message in this file a string."""
    return "\n".join(p if isinstance(p, str) else pprint.pformat(p, width=110, sort_dicts=False)
                     for p in parts)


def with_fake(scripts: list, code: str, name: str, *, before: str = None, after: str = None) -> list:
    """The page plus one fake inline script, right before or right after a
    named one: next to that one's tag, so it sees the elements that one sees."""
    at = _index(scripts, before) if before else _index(scripts, after) + 1
    beside = scripts[at] if before else scripts[at - 1]
    fake = {"kind": "inline", "name": name, "where": name, "code": code, "filename": name,
            "lineOffset": 0, "columnOffset": 0}
    if "dom_at" in beside:
        fake["dom_at"] = beside["dom_at"]
    return scripts[:at] + [fake] + scripts[at:]


def with_moved(scripts: list, name: str, *, before: str) -> list:
    """The page with one script moved to right before another, where it sees
    the elements that one sees."""
    moving = scripts[_index(scripts, name)]
    rest = [s for s in scripts if s is not moving]
    at = _index(rest, before)
    if "dom_at" in rest[at]:
        moving = dict(moving, dom_at=rest[at]["dom_at"])
    return rest[:at] + [moving] + rest[at:]


# ---------------------------------------------------------------------------
# The browser stub. It runs inside the vm context (its objects belong to the
# page's realm) and returns the hook the driver works it with: CDN globals,
# the page's elements and how many are parsed, the zero-delay timers, the
# DOMContentLoaded / load listeners. Only a stand-in for the browser goes here:
# a stand-in for one of FCC's own names would hide every early read of it
# (test_the_stub_stands_in_only_for_the_browser).
# ---------------------------------------------------------------------------

STUB_JS = r"""
(function () {
  'use strict';
  const g = globalThis;
  const noop = () => {};
  const never = () => new Promise(noop);
  g.window = g; g.self = g; g.top = g; g.parent = g; g.frames = g;

  // DOMContentLoaded listeners (on document or window) and load listeners (on
  // window) are kept: the driver fires them once every script has loaded.
  // Every other listener is dropped, as those events never fire.
  let runningNow = '';
  const readyListeners = [];
  const listen = (target) => (type, fn) => {
    const t = String(type);
    if (fn == null || !(t === 'DOMContentLoaded' || (t === 'load' && target === 'window'))) return;
    if (readyListeners.some((r) => !r.removed && r.target === target && r.type === t && r.fn === fn)) return;
    readyListeners.push({ target, type: t, fn, by: runningNow, stack: new Error().stack, removed: false });
  };
  const unlisten = (target) => (type, fn) => {
    for (const r of readyListeners) if (r.target === target && r.type === String(type) && r.fn === fn) r.removed = true;
  };

  const rect = () => ({ top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0, x: 0, y: 0 });
  const styleDecl = () => new Proxy({ setProperty: noop, removeProperty: () => '', getPropertyValue: () => '', cssText: '' }, {
    get: (t, k) => (k in t ? t[k] : ''), set: (t, k, v) => { t[k] = v; return true; },
  });

  // The page's DOM by position (setPage / parsed, from the driver): an element
  // of the templates is there once the parser has reached it, which is the
  // running script's tag.
  let page = null;  // { recs, ids: Map(id -> [index]), end: one past each one's last descendant, html, head, body }
  let parsedUpTo = Infinity;

  // An element's state (tag, id, classes, attributes) lives in a record the
  // query engine reads too. A page element's comes from the templates; any
  // other's from what scripts set. A page element sits where the templates put
  // it (parentK) unless a script took it out (gone) or put it elsewhere
  // (parent); an element a script built sits where a script put it, if anywhere.
  // A child list holds records, and text nodes as given: front, what scripts
  // put before the templates' own children (prepend, afterbegin, before one of
  // them), and kids, what they put after them (the review of Group 68, E3: all
  // went after them). An element is made from its record only when a script
  // reaches it (elOf), so the HTML a script writes costs only its records.
  const recOf = new WeakMap();
  const RECS = new WeakSet();
  const newRec = (tag, k) => {
    const rec = { tag: String(tag || 'div').toLowerCase(), id: '', cls: new Set(), attrs: new Map(), k, parentK: -1,
                  pageKids: [], front: [], kids: [], parent: null, gone: false, el: null, text: '', content: null };
    RECS.add(rec);
    if (rec.tag === 'template') rec.content = newRec('#fragment', -1);  // what it holds: its content, outside the page
    return rec;
  };
  const setClasses = (rec, text) => { rec.cls.clear(); for (const c of String(text || '').split(/\s+/)) if (c) rec.cls.add(c); };
  // The class attribute follows classList, as in a browser.
  const syncClass = (rec) => { rec.attrs.set('class', Array.from(rec.cls).join(' ')); };
  // An attribute set on a record (an element read from a script's HTML, or a
  // copy): its id and classes too; the element's own properties follow when
  // it is made (makeEl reflects every attribute).
  const setRecAttr = (rec, a, v) => {
    const n = String(a).toLowerCase();
    const s = String(v);
    rec.attrs.set(n, s);
    if (n === 'id') rec.id = s; else if (n === 'class') setClasses(rec, s);
  };
  const classList = (rec) => ({
    add: (...c) => { c.forEach((x) => rec.cls.add(String(x))); syncClass(rec); },
    remove: (...c) => { c.forEach((x) => rec.cls.delete(String(x))); syncClass(rec); },
    contains: (c) => rec.cls.has(String(c)),
    toggle: (c, force) => {
      const x = String(c);
      const on = force === undefined ? !rec.cls.has(x) : !!force;
      if (on) rec.cls.add(x); else rec.cls.delete(x);
      syncClass(rec);
      return on;
    },
    replace: (a, b) => {
      if (!rec.cls.delete(String(a))) return false;
      rec.cls.add(String(b));
      syncClass(rec);
      return true;
    },
    forEach: (fn) => rec.cls.forEach(fn), item: (i) => (Array.from(rec.cls)[i] ?? null),
    get length() { return rec.cls.size; }, get value() { return Array.from(rec.cls).join(' '); },
  });
  const camel = (s) => s.replace(/-([a-z])/g, (m, c) => c.toUpperCase());
  const kebab = (s) => 'data-' + String(s).replace(/[A-Z]/g, (c) => '-' + c.toLowerCase());
  // dataset is a view of the data-* attributes, as in a browser.
  const dataset = (rec) => new Proxy({}, {
    get: (t, k) => (typeof k === 'string' ? rec.attrs.get(kebab(k)) : undefined),
    set: (t, k, v) => { rec.attrs.set(kebab(k), String(v)); return true; },
    deleteProperty: (t, k) => { rec.attrs.delete(kebab(k)); return true; },
    has: (t, k) => typeof k === 'string' && rec.attrs.has(kebab(k)),
    ownKeys: () => Array.from(rec.attrs.keys()).filter((a) => a.startsWith('data-')).map((a) => camel(a.slice(5))),
    getOwnPropertyDescriptor: (t, k) => (typeof k === 'string' && rec.attrs.has(kebab(k))
      ? { value: rec.attrs.get(kebab(k)), writable: true, enumerable: true, configurable: true } : undefined),
  });
  const FLAGS = new Map([['checked', 'checked'], ['disabled', 'disabled'], ['hidden', 'hidden'], ['selected', 'selected'],
                         ['required', 'required'], ['readonly', 'readOnly'], ['multiple', 'multiple']]);
  const TEXTS = new Set(['type', 'name', 'title', 'href', 'src', 'value', 'placeholder']);
  // An attribute's mirror on the element's own properties (null: it went).
  const reflect = (el, rec, a, v) => {
    if (a === 'id') rec.id = v === null ? '' : v;
    else if (a === 'class') setClasses(rec, v);
    else if (FLAGS.has(a)) el[FLAGS.get(a)] = v !== null;
    else if (a === 'tabindex') el.tabIndex = v === null ? -1 : (parseInt(v, 10) || 0);
    else if (TEXTS.has(a)) el[a] = v === null ? '' : v;
  };
  const parentRec = (rec) => rec.parent || (rec.k >= 0 && !rec.gone && rec.parentK >= 0 ? page.recs[rec.parentK] : null);
  const elOf = (rec) => rec.el || makeEl(rec.tag, '', rec);
  const nodeOf = (x) => (RECS.has(x) ? elOf(x) : x);         // a child list's entry, as a script sees it
  const recIn = (node) => (RECS.has(node) ? node : recOf.get(node));  // a node's record, if it is an element
  // An element's children: those scripts put before the templates' own, a
  // page element's from the templates (parsed, still in place), then those
  // scripts put after them.
  const kidItems = (rec) => {  // as records, and text nodes as given
    const out = rec.front.slice();
    if (rec.k >= 0) {
      for (const k of rec.pageKids) { const r = page.recs[k]; if (k < parsedUpTo && !r.gone && !r.parent) out.push(r); }
    }
    return out.concat(rec.kids);
  };
  const kidsOf = (rec) => kidItems(rec).map(nodeOf);
  const connected = (rec) => {
    for (let r = rec, n = 0; r && n < 100000; n++) {
      if (r.k >= 0 && !r.parent) {
        if (r.gone || r.k >= parsedUpTo) return false;
        if (r.parentK < 0) return true;  // <html>
        r = page.recs[r.parentK];
      } else {
        r = r.parent;
      }
    }
    return false;
  };
  const takeOut = (r) => {
    if (r.parent) {
      for (const a of [r.parent.front, r.parent.kids]) { const j = a.indexOf(r); if (j >= 0) a.splice(j, 1); }
      r.parent = null;
    }
    if (r.k >= 0) r.gone = true;
  };
  // A list of nodes as they go in: a fragment's children in place of the
  // fragment (they move, not it), each as its record if it is an element.
  const unpack = (nodes) => {
    const out = [];
    for (const n of nodes) {
      const r = recIn(n);
      if (r && r.tag === '#fragment') out.push(...r.front, ...r.kids); else out.push(r || n);
    }
    return out;
  };
  // Puts nodes, in their order, first or last among rec's children.
  const adoptAll = (rec, nodes, first) => {
    const items = unpack(nodes);
    for (const x of items) if (RECS.has(x)) takeOut(x);
    if (first) rec.front.unshift(...items); else rec.kids.push(...items);
    for (const x of items) if (RECS.has(x)) x.parent = rec;
  };
  const adopt = (rec, child, first) => adoptAll(rec, [child], first);
  // Puts nodes, in their order, among p's children right before (or after)
  // ref. Beside one of the templates' own children they go right before (or
  // after) them all: the stub keeps no script's child between two of the
  // templates' (kidsOf). The review of Group 68 (E3): they went after them
  // all, in reverse order.
  const adoptBeside = (p, nodes, ref, after) => {
    const at = recIn(ref) || ref;
    const items = unpack(nodes).filter((x) => x !== at);
    for (const x of items) if (RECS.has(x)) takeOut(x);
    let list = p.front;
    let j = list.indexOf(at);
    if (j < 0) { list = p.kids; j = list.indexOf(at); }
    if (j >= 0) list.splice(after ? j + 1 : j, 0, ...items);
    else if (after) p.kids.unshift(...items);
    else p.front.push(...items);
    for (const x of items) if (RECS.has(x)) x.parent = p;
  };
  // insertAdjacentHTML / insertAdjacentElement: where the new elements go.
  const placeAdjacent = (el, rec, pos, nodes) => {
    const where = String(pos).toLowerCase();
    if (where === 'beforeend') adoptAll(rec, nodes, false);
    else if (where === 'afterbegin') adoptAll(rec, nodes, true);
    else if (where === 'beforebegin' || where === 'afterend') {
      const p = parentRec(rec);
      if (p) adoptBeside(p, nodes, el, where === 'afterend');
    }
  };
  // A plain reader of the HTML scripts write (innerHTML, insertAdjacentHTML),
  // its tags read as the HTML tokenizer reads them, by the templates' reader's
  // rules (_scan_tag, _attr_dict, _INERT, _VOID; the review of Group 68, E5):
  // its elements, nested as written, each with its attributes (a repeated
  // one's first value; a quote opens a value only right after its '=', so
  // title=Derek's is one value). Text and comments are dropped; a void element
  // closes itself, and so does a tag ending in /> inside an <svg> or <math>
  // (an HTML element's /> is ignored, as in a browser); an end tag closes up
  // to its open match (one with none is ignored), and `</ x>` is a comment;
  // a <script>, <style>, <textarea>, <title>, <noscript>, <iframe>, <xmp>,
  // <noembed> or <noframes> holds only text, which is skipped; a
  // <template>'s elements go into its content. A value's character
  // references are read (numeric ones, and the named ones in ENTITIES, by
  // their exact case); any other named one stays as written. Since the check
  // of the review's fixes (K5): a comment ends at --> or --!>, and <!--> or
  // <!---> at once; a numeric reference needs no ';' and reads 0, a surrogate
  // or one past U+10FFFF as U+FFFD and 128 to 159 by the Windows-1252 table
  // (C1_REFS); <image> is an <img>; <plaintext> holds the rest as text; and
  // an <svg>'s <foreignObject>, <desc> or <title>, or MathML's text elements,
  // hold HTML again (INTEGRATION).
  const VOID_TAGS = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param',
                             'source', 'track', 'wbr']);
  const TEXT_ONLY = new Set(['script', 'style', 'textarea', 'title', 'noscript', 'iframe', 'xmp', 'noembed',
                             'noframes']);
  // Their text is written back as it is (innerHTML's getter); a <textarea>'s
  // or a <title>'s is escaped, as a browser writes it.
  const RAW_TEXT = new Set(['script', 'style', 'noscript', 'iframe', 'xmp', 'noembed', 'noframes']);
  const FOREIGN = new Set(['svg', 'math']);
  const INTEGRATION = new Set(['foreignobject', 'desc', 'title', 'mi', 'mo', 'mn', 'ms', 'mtext',
                               'annotation-xml']);
  const C1_REFS = {
    0x80: 0x20AC, 0x82: 0x201A, 0x83: 0x0192, 0x84: 0x201E, 0x85: 0x2026, 0x86: 0x2020, 0x87: 0x2021,
    0x88: 0x02C6, 0x89: 0x2030, 0x8A: 0x0160, 0x8B: 0x2039, 0x8C: 0x0152, 0x8E: 0x017D, 0x91: 0x2018,
    0x92: 0x2019, 0x93: 0x201C, 0x94: 0x201D, 0x95: 0x2022, 0x96: 0x2013, 0x97: 0x2014, 0x98: 0x02DC,
    0x99: 0x2122, 0x9A: 0x0161, 0x9B: 0x203A, 0x9C: 0x0153, 0x9E: 0x017E, 0x9F: 0x0178,
  };
  const ENTITIES = {
    amp: '&', AMP: '&', lt: '<', LT: '<', gt: '>', GT: '>', quot: '"', QUOT: '"', apos: "'", nbsp: '\u00a0',
    hellip: '\u2026', mdash: '\u2014', ndash: '\u2013', middot: '\u00b7', bull: '\u2022', times: '\u00d7',
    deg: '\u00b0', copy: '\u00a9', reg: '\u00ae', laquo: '\u00ab', raquo: '\u00bb', lsquo: '\u2018',
    rsquo: '\u2019', ldquo: '\u201c', rdquo: '\u201d', larr: '\u2190', rarr: '\u2192', uarr: '\u2191',
    darr: '\u2193',
  };
  const unescapeHtml = (s) => String(s).replace(
    /&(?:#([xX])([0-9a-fA-F]+);?|#(\d+);?|([A-Za-z][A-Za-z0-9]*);)/g, (m, x, hex, dec, name) => {
      if (name !== undefined) return Object.prototype.hasOwnProperty.call(ENTITIES, name) ? ENTITIES[name] : m;
      const n = x ? parseInt(hex, 16) : parseInt(dec, 10);
      if (!(n > 0 && n <= 0x10FFFF) || (n >= 0xD800 && n <= 0xDFFF)) return '\uFFFD';
      return String.fromCodePoint(C1_REFS[n] || n);
    });
  const SPACE = /[ \t\n\f\r]/;
  const LETTER = /[A-Za-z]/;
  // A tag's attributes, from just past its name to the '>' that ends it:
  // {end, attrs: [[name, value]], slash (a '/' right before that '>')}, or null
  // when the text ends first (a browser drops such a tag).
  const readTag = (text, i) => {
    const n = text.length;
    const attrs = [];
    while (i < n) {
      const c = text[i];
      if (c === '>') return { end: i + 1, attrs, slash: false };
      if (c === '/' && text[i + 1] === '>') return { end: i + 2, attrs, slash: true };
      if (SPACE.test(c) || c === '/') { i++; continue; }
      let j = i + 1;  // its first character is the name's, even an '=' or a quote
      while (j < n && !SPACE.test(text[j]) && !'/>='.includes(text[j])) j++;
      const name = text.slice(i, j).toLowerCase();
      let k = j;
      while (k < n && SPACE.test(text[k])) k++;
      let value = '';
      i = j;
      if (text[k] === '=') {
        k++;
        while (k < n && SPACE.test(text[k])) k++;
        if (text[k] === '"' || text[k] === "'") {
          const close = text.indexOf(text[k], k + 1);
          if (close < 0) return null;
          value = text.slice(k + 1, close);
          i = close + 1;
        } else {
          let e = k;
          while (e < n && !SPACE.test(text[e]) && text[e] !== '>') e++;
          value = text.slice(k, e);
          i = e;
        }
      }
      attrs.push([name, unescapeHtml(value)]);
    }
    return null;
  };
  // Where a text-only element's text ends: its own end tag, `</name` then a
  // space, '/' or '>' (any case), or -1.
  const textEnd = (text, tag, from) => {
    const low = text.toLowerCase();
    for (let at = low.indexOf('</' + tag, from); at >= 0; at = low.indexOf('</' + tag, at + 1)) {
      const after = text[at + 2 + tag.length];
      if (after === undefined || after === '/' || after === '>' || SPACE.test(after)) return at;
    }
    return -1;
  };
  const readHtml = (html) => {
    const text = String(html == null ? '' : html);
    const n = text.length;
    const holder = newRec('#fragment', -1);
    const open = [holder];
    const inForeign = () => {
      for (let k = open.length - 1; k > 0; k--) {
        if (FOREIGN.has(open[k].tag)) return true;
        if (INTEGRATION.has(open[k].tag) && open.slice(0, k).some((r) => FOREIGN.has(r.tag))) return false;
      }
      return false;
    };
    let i = 0;
    while (i < n) {
      i = text.indexOf('<', i);
      if (i < 0) break;
      const c = text[i + 1] || '';
      if (text.startsWith('<!--', i)) {
        if (text[i + 4] === '>') i += 5;  // <!--> ends at once
        else if (text.startsWith('->', i + 4)) i += 6;  // and so does <!--->
        else {
          const a = text.indexOf('-->', i + 4);
          const b = text.indexOf('--!>', i + 4);
          const e = a < 0 ? b : b < 0 ? a : Math.min(a, b);
          i = e < 0 ? n : e + (e === b ? 4 : 3);
        }
      } else if (c === '!' || c === '?') {  // a doctype, a CDATA section, ...: a comment, to the next '>'
        const e = text.indexOf('>', i + 2);
        i = e < 0 ? n : e + 1;
      } else if (c === '/') {
        const e = text.indexOf('>', i + 2);
        if (LETTER.test(text[i + 2] || '')) {
          let j = i + 3;
          while (j < n && !SPACE.test(text[j]) && text[j] !== '/' && text[j] !== '>') j++;
          const t = text.slice(i + 2, j).toLowerCase();
          for (let k = open.length - 1; k > 0; k--) if ((open[k].closes || open[k].tag) === t) { open.length = k; break; }
        }
        i = e < 0 ? n : e + 1;  // `</>` is dropped, and `</ x>` is a comment
      } else if (!LETTER.test(c)) {
        i += 1;  // a '<' that starts no tag is text
      } else {
        let j = i + 2;
        while (j < n && !SPACE.test(text[j]) && text[j] !== '/' && text[j] !== '>') j++;
        const named = text.slice(i + 1, j).toLowerCase();
        const tag = named === 'image' && !inForeign() ? 'img' : named;
        const read = readTag(text, j);
        if (!read) break;
        const r = newRec(tag, -1);
        for (const [a, v] of read.attrs) if (!r.attrs.has(a)) setRecAttr(r, a, v);
        adopt(open[open.length - 1], r);
        i = read.end;
        if (tag === 'plaintext' && !inForeign()) break;  // the rest is its text
        if (TEXT_ONLY.has(tag) && !inForeign()) {
          const close = textEnd(text, tag, i);
          if (close < 0) break;
          const gt = text.indexOf('>', close);
          i = gt < 0 ? n : gt + 1;
        } else if (!VOID_TAGS.has(tag) && !(read.slash && (FOREIGN.has(tag) || inForeign()))) {
          open.push(tag === 'template' ? Object.assign(r.content, { closes: 'template' }) : r);
        }
      }
    }
    return holder.kids.slice();
  };
  // An element's children as HTML (innerHTML's getter; the review of Group
  // 68, E4: it gave back the last string set, so += dropped children or
  // brought back old ones): what kidsOf lists, each element with its
  // attributes and its own children, a text node as text. An element's own
  // text (textContent) is read as coming before its children. A <template>'s
  // is its content's.
  const escText = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/\u00a0/g, '&nbsp;');
  const escAttr = (s) => String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/\u00a0/g, '&nbsp;');
  const outerHtml = (node) => {
    const r = recIn(node);
    if (!r) return node && node.nodeType === 3 ? escText(node.data ?? node.textContent ?? '') : '';
    const attrs = Array.from(r.attrs).map(([a, v]) => ' ' + a + '="' + escAttr(v) + '"').join('');
    return VOID_TAGS.has(r.tag) ? '<' + r.tag + attrs + '>'
      : '<' + r.tag + attrs + '>' + innerHtml(r) + '</' + r.tag + '>';
  };
  const innerHtml = (rec) => {
    const own = rec.content || rec;
    const text = rec.text ? (RAW_TEXT.has(rec.tag) ? rec.text : escText(rec.text)) : '';
    return text + kidItems(own).map(outerHtml).join('');
  };
  // A copy of an element's record: its attributes and, with deep, copies of
  // its children (a <template>'s content's too).
  const cloneRec = (r, deep) => {
    const c = newRec(r.tag, -1);
    for (const [a, v] of r.attrs) setRecAttr(c, a, v);
    if (deep) {
      for (const x of kidItems(r)) if (RECS.has(x)) adopt(c, cloneRec(x, true));
      if (r.content) for (const x of kidItems(r.content)) if (RECS.has(x)) adopt(c.content, cloneRec(x, true));
    }
    return c;
  };
  // Takes every child out, and the element's own text (E4: a text set before
  // stayed, and innerHTML's getter wrote it back).
  const clearKids = (rec) => {
    for (const c of rec.front.splice(0).concat(rec.kids.splice(0))) if (RECS.has(c)) c.parent = null;
    if (rec.k >= 0) for (const k of rec.pageKids) if (k < parsedUpTo && !page.recs[k].parent) page.recs[k].gone = true;
    rec.text = '';
  };
  const sibling = (el, rec, step) => {
    const p = parentRec(rec);
    const a = p ? kidsOf(p) : [];
    const j = a.indexOf(el);
    return j < 0 ? null : (a[j + step] || null);
  };
  const makeEl = (tag, id, rec) => {
    rec = rec || newRec(tag, -1);
    const name = rec.tag.toUpperCase();
    const el = {
      tagName: name, nodeName: name, nodeType: 1,
      outerHTML: '', value: '', type: '', name: '', title: '', placeholder: '', href: '', src: '',
      checked: false, disabled: false, hidden: false, selected: false, required: false, readOnly: false, multiple: false,
      tabIndex: -1, style: styleDecl(), dataset: dataset(rec), classList: classList(rec), options: [], selectedOptions: [], files: [],
      offsetWidth: 0, offsetHeight: 0, offsetTop: 0, offsetLeft: 0, offsetParent: null,
      clientWidth: 0, clientHeight: 0, scrollWidth: 0, scrollHeight: 0, scrollTop: 0, scrollLeft: 0,
      selectionStart: 0, selectionEnd: 0, selectedIndex: -1,
      appendChild(c) { adopt(rec, c); return c; }, append(...c) { adoptAll(rec, c, false); },
      prepend(...c) { adoptAll(rec, c, true); },
      removeChild(c) { const r = recOf.get(c); if (r) takeOut(r); return c; },
      replaceChild(c, old) {
        const r = recOf.get(old);
        if (r) { adoptBeside(rec, [c], old, false); takeOut(r); } else adopt(rec, c);
        return old;
      },
      insertBefore(c, ref) { if (ref) adoptBeside(rec, [c], ref, false); else adopt(rec, c); return c; },
      insertAdjacentHTML(pos, html) { placeAdjacent(el, rec, pos, readHtml(html)); },
      insertAdjacentElement(pos, e) { placeAdjacent(el, rec, pos, [e]); return e; }, insertAdjacentText: noop,
      remove() { takeOut(rec); },
      replaceWith(...c) { const p = parentRec(rec); if (p) adoptBeside(p, c, el, false); takeOut(rec); },
      before(...c) { const p = parentRec(rec); if (p) adoptBeside(p, c, el, false); },
      after(...c) { const p = parentRec(rec); if (p) adoptBeside(p, c, el, true); },
      replaceChildren(...c) { clearKids(rec); adoptAll(rec, c, false); },
      cloneNode(deep) { return elOf(cloneRec(rec, !!deep)); },
      setAttribute(a, v) { const n = String(a).toLowerCase(); const s = String(v); rec.attrs.set(n, s); reflect(el, rec, n, s); },
      getAttribute(a) { const n = String(a).toLowerCase(); return rec.attrs.has(n) ? rec.attrs.get(n) : null; },
      hasAttribute(a) { return rec.attrs.has(String(a).toLowerCase()); },
      removeAttribute(a) { const n = String(a).toLowerCase(); rec.attrs.delete(n); reflect(el, rec, n, null); },
      toggleAttribute(a, force) {
        const on = force === undefined ? !el.hasAttribute(a) : !!force;
        if (on) el.setAttribute(a, ''); else el.removeAttribute(a);
        return on;
      },
      getAttributeNames: () => Array.from(rec.attrs.keys()),
      addEventListener: noop, removeEventListener: noop, dispatchEvent: () => true,
      querySelector: (s) => query(s, rec, true), querySelectorAll: (s) => query(s, rec, false),
      getElementsByTagName: (t) => query(String(t), rec, false),
      getElementsByClassName: (c) => query(classSelector(c), rec, false),
      closest: (s) => closestOf(rec, s), matches: (s) => matchesSelector(rec, s),
      contains: (o) => { for (let r = recOf.get(o); r; r = parentRec(r)) if (r === rec) return true; return false; },
      hasChildNodes: () => kidsOf(rec).length > 0,
      focus: noop, blur: noop, click: noop, select: noop, setSelectionRange: noop,
      scrollIntoView: noop, scrollTo: noop, scrollBy: noop,
      getBoundingClientRect: rect, getClientRects: () => [],
      animate: () => ({ finished: Promise.resolve(), cancel: noop }),
      showModal: noop, show: noop, close: noop, attachShadow: () => makeEl('#shadow'),
      checkValidity: () => true, reportValidity: () => true, setCustomValidity: noop,
    };
    const read = (get) => ({ get, enumerable: true, configurable: true });
    const kept = (get, set) => ({ get, set, enumerable: true, configurable: true });
    Object.defineProperties(el, {
      id: kept(() => rec.id, (v) => { rec.id = String(v); rec.attrs.set('id', rec.id); }),
      className: kept(() => Array.from(rec.cls).join(' '), (v) => { setClasses(rec, v); rec.attrs.set('class', String(v)); }),
      innerHTML: kept(() => innerHtml(rec), (v) => {
        if (TEXT_ONLY.has(rec.tag)) { clearKids(rec); rec.text = String(v); return; }  // it holds only text
        const into = rec.content || rec;  // a <template>'s go into its content
        clearKids(into);
        adoptAll(into, readHtml(v), false);
      }),
      innerText: kept(() => rec.text, (v) => { clearKids(rec); rec.text = String(v); }),
      textContent: kept(() => rec.text, (v) => { clearKids(rec); rec.text = String(v); }),
      parentNode: read(() => {
        const p = parentRec(rec);
        return p ? elOf(p) : (rec.k >= 0 && !rec.gone && rec.parentK < 0 ? g.document : null);
      }),
      parentElement: read(() => { const p = parentRec(rec); return p ? elOf(p) : null; }),
      ownerDocument: read(() => g.document),
      isConnected: read(() => connected(rec)),
      children: read(() => kidsOf(rec)), childNodes: read(() => kidsOf(rec)),
      childElementCount: read(() => kidsOf(rec).length),
      firstChild: read(() => kidsOf(rec)[0] || null), firstElementChild: read(() => kidsOf(rec)[0] || null),
      lastChild: read(() => kidsOf(rec).slice(-1)[0] || null), lastElementChild: read(() => kidsOf(rec).slice(-1)[0] || null),
      nextSibling: read(() => sibling(el, rec, 1)), nextElementSibling: read(() => sibling(el, rec, 1)),
      previousSibling: read(() => sibling(el, rec, -1)), previousElementSibling: read(() => sibling(el, rec, -1)),
    });
    if (id) rec.id = String(id);
    rec.el = el;
    recOf.set(el, rec);
    if (rec.content) Object.defineProperty(el, 'content', read(() => elOf(rec.content)));
    for (const [a, v] of rec.attrs) reflect(el, rec, a, v);
    return el;
  };

  // What the stub reads of a selector: a list of chains of compound selectors
  // (a type or *, #id, .class, [attr], [attr="v"] with = ~= ^= $= *= |=)
  // joined by a space (a descendant) or > (a child). Anything else (a
  // pseudo-class, :scope, + or ~, a namespace, an attribute's case flag, an
  // escape) can't be read exactly: see unknownAnswer below.
  const SEL_TAG = /^(\*|[A-Za-z][\w-]*)/;
  const SEL_ID = /^#([\w-]+)/;
  const SEL_CLASS = /^\.([\w-]+)/;
  const SEL_ATTR = /^\[\s*([\w-]+)\s*(?:([~|^$*]?=)\s*(?:"([^"]*)"|'([^']*)'|([\w-]+))\s*)?\]/;
  const SEL_JOIN = /^\s*>\s*|^\s+/;
  const selectors = new Map();
  const splitList = (s) => {
    const out = [];
    let depth = 0, quote = '', start = 0;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (quote) { if (c === '\\') i += 1; else if (c === quote) quote = ''; continue; }
      if (c === '"' || c === "'") quote = c;
      else if (c === '[' || c === '(') depth += 1;
      else if (c === ']' || c === ')') depth -= 1;
      else if (c === ',' && depth === 0) { out.push(s.slice(start, i)); start = i + 1; }
    }
    out.push(s.slice(start));
    return out;
  };
  const parseChain = (s) => {
    const chain = [];
    let rest = s;
    while (rest) {
      let m;
      if (chain.length) {
        if (!(m = SEL_JOIN.exec(rest))) return null;
        chain.push(m[0].includes('>') ? '>' : ' ');
        rest = rest.slice(m[0].length);
      }
      const c = { tag: null, id: null, classes: [], attrs: [] };
      let any = false;
      if ((m = SEL_TAG.exec(rest))) { if (m[1] !== '*') c.tag = m[1].toLowerCase(); rest = rest.slice(m[0].length); any = true; }
      for (;;) {
        if ((m = SEL_ID.exec(rest))) c.id = m[1];
        else if ((m = SEL_CLASS.exec(rest))) c.classes.push(m[1]);
        else if ((m = SEL_ATTR.exec(rest))) c.attrs.push({ name: m[1].toLowerCase(), op: m[2] || '', value: m[3] ?? m[4] ?? m[5] ?? '' });
        else break;
        rest = rest.slice(m[0].length);
        any = true;
      }
      if (!any) return null;
      chain.push(c);
    }
    return chain.length ? chain : null;
  };
  const parseSelector = (text) => {
    const key = String(text);
    if (!selectors.has(key)) {
      const chains = splitList(key).map((part) => parseChain(part.trim()));
      selectors.set(key, chains.length && chains.every(Boolean) ? chains : null);
    }
    return selectors.get(key);
  };
  const matchCompound = (c, rec) => {
    if ((c.tag && rec.tag !== c.tag) || (c.id !== null && rec.id !== c.id)) return false;
    for (const x of c.classes) if (!rec.cls.has(x)) return false;
    for (const a of c.attrs) {
      const v = rec.attrs.get(a.name);
      const w = a.value;
      if (v === undefined || (a.op === '=' && v !== w) || (a.op === '~=' && !v.split(/\s+/).includes(w))
          || (a.op === '^=' && !(w && v.startsWith(w))) || (a.op === '$=' && !(w && v.endsWith(w)))
          || (a.op === '*=' && !(w && v.includes(w))) || (a.op === '|=' && v !== w && !v.startsWith(w + '-'))) return false;
    }
    return true;
  };
  const matchUp = (chain, j, rec) => {
    if (j < 0) return true;
    for (let p = parentRec(rec); p; p = parentRec(p)) {
      if (matchCompound(chain[j], p) && matchUp(chain, j - 2, p)) return true;
      if (chain[j + 1] === '>') return false;
    }
    return false;
  };
  const matchChain = (chain, rec) => matchCompound(chain[chain.length - 1], rec) && matchUp(chain, chain.length - 3, rec);

  // A selector the stub can't read is judged by what it can read of it: the
  // last compound of each comma-separated part (its subject), with its
  // pseudo-classes and pseudo-elements left out. Every element the selector
  // matches matches that, so when no element in reach matches it (none above
  // the running script, none in the scope, no ancestor for closest), the
  // answer is what a browser's would be: null, or nothing. Otherwise the
  // stub can't tell which element, if any, a browser finds, so it answers
  // without inventing a throw (unknownAnswer): querySelector and closest a
  // dummy element (detached, as for an id the templates lack; one per scope
  // and selector), querySelectorAll an empty list. matches answers false,
  // which can't throw. A selector it can't read even so (an escape, a
  // namespace, an attribute's case flag) always gets that answer, and so does
  // one that isn't valid at all, which a browser would throw on.
  const SEL_PSEUDO = /^::?[\w-]+(?:\((?:[^()"']|"[^"]*"|'[^']*'|\((?:[^()"']|"[^"]*"|'[^']*')*\))*\))?/;
  const SEL_ANY_JOIN = /^\s*[>+~]\s*|^\s+/;
  const subjectOf = (text) => {
    let rest = text.trim();
    let last = null;
    while (rest) {
      const c = { tag: null, id: null, classes: [], attrs: [] };
      let any = false;
      let m;
      if ((m = SEL_TAG.exec(rest))) { if (m[1] !== '*') c.tag = m[1].toLowerCase(); rest = rest.slice(m[0].length); any = true; }
      for (;;) {
        if ((m = SEL_ID.exec(rest))) c.id = m[1];
        else if ((m = SEL_CLASS.exec(rest))) c.classes.push(m[1]);
        else if ((m = SEL_ATTR.exec(rest))) c.attrs.push({ name: m[1].toLowerCase(), op: m[2] || '', value: m[3] ?? m[4] ?? m[5] ?? '' });
        else if (!(m = SEL_PSEUDO.exec(rest))) break;  // a pseudo-class only narrows: left out
        rest = rest.slice(m[0].length);
        any = true;
      }
      if (!any) return null;
      last = c;
      if (!rest) break;
      if (!(m = SEL_ANY_JOIN.exec(rest))) return null;
      rest = rest.slice(m[0].length);
    }
    return last;
  };
  const subjects = new Map();
  const subjectsOf = (text) => {  // each part's subject, or null if one can't be read even so
    const key = String(text);
    if (!subjects.has(key)) {
      const parts = splitList(key).map(subjectOf);
      subjects.set(key, parts.length && parts.every(Boolean) ? parts : null);
    }
    return subjects.get(key);
  };
  const dummies = new WeakMap();  // a scope (an element's record, or DOC) -> selector -> its dummy
  const DOC = {};
  const unknownAnswer = (scope, s, one) => {
    if (!one) return [];
    const key = scope || DOC;
    if (!dummies.has(key)) dummies.set(key, new Map());
    const mine = dummies.get(key);
    if (!mine.has(s)) mine.set(s, makeEl('div'));
    return mine.get(s);
  };
  // How an element is tested against a selector: exactly, or (one the stub
  // can't read) against its subjects, which tells only that it could match.
  const tester = (s) => {
    const list = parseSelector(s);
    if (list) return { exact: true, test: (rec) => list.some((ch) => matchChain(ch, rec)) };
    const parts = subjectsOf(s);
    return parts ? { exact: false, test: (rec) => parts.some((c) => matchCompound(c, rec)) } : null;
  };
  const matchesSelector = (rec, s) => { const list = parseSelector(s); return !!list && list.some((ch) => matchChain(ch, rec)); };
  const closestOf = (rec, s) => {
    const how = tester(s);
    if (!how) return unknownAnswer(rec, 'closest ' + s, true);
    for (let r = rec; r; r = parentRec(r)) {
      if (how.test(r)) return how.exact ? elOf(r) : unknownAnswer(rec, 'closest ' + s, true);
    }
    return null;
  };
  const classSelector = (names) => String(names).trim().split(/\s+/).filter(Boolean).map((n) => '.' + n).join('') || ':none';
  // Visits every element under rec, in document order, until visit says
  // stop: each one's children as kidsOf lists them (the templates' own,
  // parsed and still in place, then what scripts put in, built or moved), so
  // an element a script built and put in is found, under the page or under
  // one a script built, a dummy included. A text node a script put in is no
  // element. (A stack of records: no element is made for one not found.)
  const walkUnder = (rec, visit) => {
    const stack = [];
    const pushKids = (r) => {
      for (let j = r.kids.length - 1; j >= 0; j--) { const c = r.kids[j]; if (RECS.has(c)) stack.push(c); }
      if (r.k >= 0) {
        for (let j = r.pageKids.length - 1; j >= 0; j--) {
          const k = r.pageKids[j];
          const c = page.recs[k];
          if (k < parsedUpTo && !c.gone && !c.parent) stack.push(c);
        }
      }
      for (let j = r.front.length - 1; j >= 0; j--) { const c = r.front[j]; if (RECS.has(c)) stack.push(c); }
    };
    pushKids(rec);
    while (stack.length) {
      const r = stack.pop();
      if (visit(r)) return true;
      pushKids(r);
    }
    return false;
  };
  // The whole page, from <html> (document's queries), until visit says stop.
  const walkPage = (visit) => {
    if (!page || page.html < 0 || page.html >= parsedUpTo || page.recs[page.html].gone) return false;
    const root = page.recs[page.html];
    return visit(root) || walkUnder(root, visit);
  };
  // The elements a query finds, in document order: under an element (its
  // own), or in the whole page (document's). Without the templates' elements
  // (a list of scripts made by hand), document's finds nothing.
  const query = (s, scope, one) => {
    if (!scope && !page) return one ? null : [];
    const how = tester(s);
    if (!how) return unknownAnswer(scope, String(s), one);
    const out = [];
    let first = null;
    let unsure = false;
    const visit = (r) => {
      if (!how.test(r)) return false;
      if (!how.exact) { unsure = true; return true; }  // it could match here: which, the stub can't tell
      if (one) { first = r; return true; }
      out.push(elOf(r));
      return false;
    };
    if (scope) walkUnder(scope, visit); else walkPage(visit);
    if (unsure) return unknownAnswer(scope, String(s), one);
    return one ? (first ? elOf(first) : null) : out;
  };

  // matchMedia answers as the window the stub describes (innerWidth and
  // innerHeight: 1600 x 1300, the visual baselines' viewport, a desktop):
  // width and height and their min- / max- forms in px, em or rem,
  // orientation, a fine pointer that can hover. Any other feature (range
  // syntax, prefers-*) never matches.
  const mediaLength = (v) => {
    const m = /^(-?\d*\.?\d+)(px|em|rem)?$/.exec(String(v).trim());
    return m ? parseFloat(m[1]) * (m[2] && m[2] !== 'px' ? 16 : 1) : NaN;
  };
  const mediaFeature = (text) => {
    const m = /^\(\s*([a-z-]+)\s*(?::\s*(.+?))?\s*\)$/.exec(text);
    if (!m) return false;
    const [, feature, value] = m;
    const dim = /^(min-|max-)?(width|height|device-width|device-height)$/.exec(feature);
    if (dim) {
      const have = { width: g.innerWidth, height: g.innerHeight, 'device-width': g.screen.width,
                     'device-height': g.screen.height }[dim[2]];
      if (value === undefined) return have > 0;
      const want = mediaLength(value);
      if (Number.isNaN(want)) return false;
      return dim[1] === 'min-' ? have >= want : dim[1] === 'max-' ? have <= want : have === want;
    }
    if (feature === 'orientation') return value === (g.innerWidth >= g.innerHeight ? 'landscape' : 'portrait');
    if (feature === 'pointer' || feature === 'any-pointer') return value === undefined || value === 'fine';
    if (feature === 'hover' || feature === 'any-hover') return value === undefined || value === 'hover';
    return false;
  };
  const mediaMatches = (text) => {
    const all = String(text).trim().toLowerCase();
    return !all || all.split(',').some((one) => {
      let q = one.trim();
      const not = q.startsWith('not ');
      if (not) q = q.slice(4).trim();
      if (q.startsWith('only ')) q = q.slice(5).trim();
      const ok = q.split(/\s+and\s+/).every((p) => p === 'all' || p === 'screen' || mediaFeature(p));
      return not ? !ok : ok;
    });
  };

  class EventTarget { addEventListener() {} removeEventListener() {} dispatchEvent() { return true; } }
  class Node extends EventTarget {}
  Object.assign(Node, { ELEMENT_NODE: 1, TEXT_NODE: 3, COMMENT_NODE: 8, DOCUMENT_NODE: 9, DOCUMENT_FRAGMENT_NODE: 11 });
  class Element extends Node {}
  class HTMLElement extends Element {}
  Object.assign(g, { EventTarget, Node, Element, HTMLElement });
  for (const n of ['HTMLInputElement', 'HTMLTextAreaElement', 'HTMLSelectElement', 'HTMLButtonElement',
                   'HTMLDivElement', 'HTMLAnchorElement', 'HTMLFormElement', 'HTMLOptionElement',
                   'HTMLImageElement', 'HTMLCanvasElement', 'HTMLDialogElement', 'SVGElement']) g[n] = class extends HTMLElement {};
  g.NodeFilter = { SHOW_ALL: 0xFFFFFFFF, SHOW_ELEMENT: 1, SHOW_TEXT: 4, FILTER_ACCEPT: 1, FILTER_REJECT: 2, FILTER_SKIP: 3 };

  // The document. With the page's elements (setPage): <body> once the parser
  // has reached it (null in a <head> script), an element of the templates once
  // it is parsed, by id or by a selector (one the stub can't read exactly:
  // unknownAnswer), and an element a script put in the page. An id the
  // templates don't have, that no script put in the page, still gets a dummy
  // element (code the stub never runs may build it), and so does one whose
  // every element a script took out. Without them (a list of scripts made by
  // hand): a dummy for every id, a body, and no document query finds anything.
  const byId = new Map();
  const without = { body: makeEl('body'), head: makeEl('head'), html: makeEl('html') };
  const pageEl = (k) => elOf(page.recs[k]);
  g.document = {
    nodeType: 9, defaultView: g, currentScript: null,
    get body() { return page ? (page.body >= 0 && page.body < parsedUpTo ? pageEl(page.body) : null) : without.body; },
    get head() { return page ? (page.head >= 0 ? pageEl(page.head) : null) : without.head; },
    get documentElement() { return page ? (page.html >= 0 ? pageEl(page.html) : null) : without.html; },
    get activeElement() { return g.document.body || g.document.documentElement; },
    readyState: 'loading', visibilityState: 'visible', hidden: false,
    title: '', cookie: '', referrer: '', URL: 'http://fcc.test/', characterSet: 'UTF-8',
    fonts: { ready: never(), check: () => true, addEventListener: noop, removeEventListener: noop },
    getElementById(id) {
      const s = String(id);
      const where = page ? page.ids.get(s) : null;
      let below = false;
      if (where) {
        for (const k of where) {
          if (page.recs[k].id !== s) continue;  // a script changed it
          if (k >= parsedUpTo) below = true;
          else if (connected(page.recs[k])) return pageEl(k);
        }
      }
      // One a script put in the page, or gave this id: the first there.
      let put = null;
      walkPage((r) => { if (r.id !== s) return false; put = r; return true; });
      if (put) return elOf(put);
      if (below) return null;  // not parsed yet: below the running script
      if (!byId.has(s)) byId.set(s, makeEl('div', s));
      return byId.get(s);
    },
    createElement: (tag) => makeEl(tag), createElementNS: (ns, tag) => makeEl(tag),
    createTextNode: (t) => ({ nodeType: 3, textContent: String(t), data: String(t) }),
    createComment: () => ({ nodeType: 8 }), createDocumentFragment: () => makeEl('#fragment'),
    createTreeWalker: () => ({ nextNode: () => null, currentNode: null }),
    createRange: () => ({ selectNodeContents: noop, collapse: noop, setStart: noop, setEnd: noop, getBoundingClientRect: rect }),
    createEvent: () => ({ initEvent: noop }),
    querySelector: (s) => query(s, null, true), querySelectorAll: (s) => query(s, null, false),
    getElementsByTagName: (t) => query(String(t), null, false),
    getElementsByClassName: (c) => query(classSelector(c), null, false),
    getElementsByName: (n) => query('[name="' + String(n).replace(/["\\]/g, '') + '"]', null, false),
    addEventListener: listen('document'), removeEventListener: unlisten('document'), dispatchEvent: () => true,
    hasFocus: () => true, elementFromPoint: () => null, elementsFromPoint: () => [], getSelection: () => null,
    execCommand: () => false,
  };

  class Event {
    constructor(type, init) { this.type = type; Object.assign(this, init || {}); }
    preventDefault() { this.defaultPrevented = true; } stopPropagation() {} stopImmediatePropagation() {}
  }
  class CustomEvent extends Event { constructor(type, init) { super(type, init); this.detail = init && init.detail; } }
  Object.assign(g, { Event, CustomEvent });
  for (const n of ['KeyboardEvent', 'MouseEvent', 'PointerEvent', 'FocusEvent', 'InputEvent', 'UIEvent',
                   'TouchEvent', 'WheelEvent', 'ErrorEvent', 'PromiseRejectionEvent']) g[n] = class extends Event {};
  for (const n of ['MutationObserver', 'ResizeObserver', 'IntersectionObserver']) {
    g[n] = class { observe() {} unobserve() {} disconnect() {} takeRecords() { return []; } };
  }

  // Storage starts empty, as on a first visit.
  const storage = () => {
    const m = new Map();
    return {
      getItem: (k) => (m.has(String(k)) ? m.get(String(k)) : null), setItem: (k, v) => { m.set(String(k), String(v)); },
      removeItem: (k) => { m.delete(String(k)); }, clear: () => m.clear(),
      key: (i) => { const keys = Array.from(m.keys()); return i < keys.length ? keys[i] : null; },
      get length() { return m.size; },
    };
  };
  g.localStorage = storage();
  g.sessionStorage = storage();

  g.navigator = {
    userAgent: 'fcc-load-order-canary', platform: 'Win32', vendor: '', language: 'en-US', languages: ['en-US', 'en'],
    maxTouchPoints: 0, hardwareConcurrency: 4, onLine: true, cookieEnabled: true,
    clipboard: { writeText: () => Promise.resolve(), readText: () => Promise.resolve('') },
    wakeLock: { request: never }, permissions: { query: never }, mediaDevices: {}, sendBeacon: () => true,
  };
  g.location = {
    href: 'http://fcc.test/', origin: 'http://fcc.test', protocol: 'http:', host: 'fcc.test', hostname: 'fcc.test',
    port: '', pathname: '/', search: '', hash: '', reload: noop, assign: noop, replace: noop,
    toString() { return this.href; },
  };
  g.history = { length: 1, state: null, pushState: noop, replaceState: noop, back: noop, forward: noop, go: noop };
  g.screen = { width: 1600, height: 1300, availWidth: 1600, availHeight: 1300, colorDepth: 24,
               orientation: { type: 'landscape-primary', angle: 0, addEventListener: noop } };
  Object.assign(g, {
    innerWidth: 1600, innerHeight: 1300, outerWidth: 1600, outerHeight: 1300, devicePixelRatio: 1,
    scrollX: 0, scrollY: 0, pageXOffset: 0, pageYOffset: 0, name: '', closed: false, isSecureContext: true,
    origin: 'http://fcc.test',
  });

  // A zero-delay setTimeout or setInterval (no delay, or one <= 0) is kept
  // for the driver, with what queued it (what was running): the driver runs
  // it right after the script that queued it and that script's microtasks
  // (a browser may run it there, before a later script loads: FCC sends
  // every response no-store, so the parser waits on the network at each
  // script), or, if a DOMContentLoaded or load handler queued it, once every
  // handler of that event has run. An interval runs once. Longer timers,
  // animation frames and idle callbacks never fire, and fetch never answers.
  // A microtask runs when the script that queued it ends (the context's
  // microtaskMode), as in a browser.
  let timerId = 0;
  const zeroTimers = [];
  const queueTimer = (fn, ms, args) => {
    const id = ++timerId;
    if (typeof fn === 'function' && !(Number(ms) > 0)) zeroTimers.push({ id, fn, args, by: runningNow });
    return id;
  };
  const clearTimer = (id) => { const k = zeroTimers.findIndex((t) => t.id === id); if (k >= 0) zeroTimers.splice(k, 1); };
  Object.assign(g, {
    setTimeout: (fn, ms, ...args) => queueTimer(fn, ms, args), clearTimeout: clearTimer,
    setInterval: (fn, ms, ...args) => queueTimer(fn, ms, args), clearInterval: clearTimer,
    requestAnimationFrame: () => ++timerId, cancelAnimationFrame: noop,
    requestIdleCallback: () => ++timerId, cancelIdleCallback: noop,
    queueMicrotask: (fn) => { Promise.resolve().then(fn); },
    fetch: never,
    performance: { now: () => 0, timeOrigin: 0, mark: noop, measure: noop, getEntriesByName: () => [], getEntriesByType: () => [] },
    alert: noop, confirm: () => false, prompt: () => null, open: () => null, print: noop, focus: noop, blur: noop,
    close: noop, stop: noop, scroll: noop, scrollTo: noop, scrollBy: noop, postMessage: noop,
    getSelection: () => null, getComputedStyle: () => styleDecl(),
    matchMedia: (q) => ({ matches: mediaMatches(q), media: String(q), onchange: null, addEventListener: noop,
                          removeEventListener: noop, addListener: noop, removeListener: noop }),
    addEventListener: listen('window'), removeEventListener: unlisten('window'), dispatchEvent: () => true,
    CSS: { supports: () => true, escape: (s) => String(s) },
  });
  g.Image = class Image { constructor() { this.complete = false; } };
  g.Audio = class Audio { play() { return Promise.resolve(); } pause() {} };
  g.AbortController = class AbortController {
    constructor() { this.signal = { aborted: false, addEventListener: noop, removeEventListener: noop }; }
    abort() { this.signal.aborted = true; }
  };
  g.AbortSignal = { timeout: () => ({ aborted: false, addEventListener: noop, removeEventListener: noop }) };
  g.FormData = class FormData { append() {} set() {} get() { return null; } };
  g.Headers = class Headers { append() {} set() {} get() { return null; } has() { return false; } };
  g.Blob = class Blob {};
  g.File = class File {};
  g.FileReader = class FileReader { readAsText() {} readAsDataURL() {} };
  g.DOMParser = class DOMParser { parseFromString() { return g.document; } };
  g.BroadcastChannel = class BroadcastChannel { postMessage() {} close() {} addEventListener() {} };

  // What each CDN library sets on window (CDN_GLOBALS in the test names them).
  class Widget {
    show() {} hide() {} toggle() {} dispose() {} handleUpdate() {} update() {}
    static getInstance() { return null; }
    static getOrCreateInstance() { return new this(); }
  }
  const bootstrap = {};
  for (const n of ['Modal', 'Offcanvas', 'Tooltip', 'Popover', 'Toast', 'Collapse', 'Dropdown', 'Tab',
                   'ScrollSpy', 'Alert', 'Button', 'Carousel']) bootstrap[n] = class extends Widget {};
  const swal = {
    fire: never, mixin: () => swal, close: noop, isVisible: () => false, isLoading: () => false,
    getPopup: () => null, getContainer: () => null, getHtmlContainer: () => null, getInput: () => null,
    getConfirmButton: () => null, getCancelButton: () => null, getDenyButton: () => null,
    showLoading: noop, hideLoading: noop, update: noop, showValidationMessage: noop, resetValidationMessage: noop,
    clickConfirm: noop, clickCancel: noop,
    DismissReason: { cancel: 'cancel', backdrop: 'backdrop', close: 'close', esc: 'esc', timer: 'timer' },
  };
  class QRCode {
    clear() {} makeCode() {}
    static get CorrectLevel() { return { L: 1, M: 0, Q: 3, H: 2 }; }
  }
  const cdnStandIns = { bootstrap, Sweetalert2: swal, Swal: swal, SweetAlert: swal, swal, sweetAlert: swal, QRCode };

  return {
    // What the driver tells the stub: what is running now (a listener or a
    // zero-delay timer added is stamped with it), and the document's
    // readyState.
    running(label) { runningNow = String(label); },
    readyState(state) { g.document.readyState = state; },
    // The zero-delay timers queued since the last call, in order, each with
    // what queued it (by).
    takeTimers() { return zeroTimers.splice(0); },
    // The page's elements (read_page_scripts' dom: each one's tag, attributes
    // and parent's index, in document order), then how many are parsed now.
    setPage(spec) {
      const recs = spec.elements.map((e, k) => {
        const rec = newRec(e.tag, k);
        rec.parentK = e.parent;
        for (const [a, v] of Object.entries(e.attrs || {})) {
          rec.attrs.set(a, v);
          if (a === 'id') rec.id = v; else if (a === 'class') setClasses(rec, v);
        }
        return rec;
      });
      const ids = new Map();
      for (const rec of recs) {
        if (rec.parentK >= 0) recs[rec.parentK].pageKids.push(rec.k);
        if (rec.id) { if (!ids.has(rec.id)) ids.set(rec.id, []); ids.get(rec.id).push(rec.k); }
      }
      const end = new Array(recs.length);
      for (let k = recs.length - 1; k >= 0; k--) {
        const kids = recs[k].pageKids;
        end[k] = kids.length ? end[kids[kids.length - 1]] : k + 1;
      }
      page = { recs, ids, end, html: spec.html, head: spec.head, body: spec.body };
      parsedUpTo = 0;
    },
    parsed(n) { if (typeof n === 'number' && n > parsedUpTo) parsedUpTo = n; },
    parsedAll() { parsedUpTo = Infinity; },
    // The live listeners for DOMContentLoaded (document's, then window's, as
    // the event bubbles) or load (window's, then window.onload), in order.
    readyListeners(type) {
      const out = [];
      for (const target of (type === 'DOMContentLoaded' ? ['document', 'window'] : ['window'])) {
        for (const r of readyListeners) if (r.target === target && r.type === type) out.push(r);
      }
      if (type === 'load' && typeof g.onload === 'function') {
        out.push({ target: 'window', type, fn: g.onload, by: 'window.onload', stack: '', removed: false });
      }
      return out;
    },
    fire(r) {
      const target = r.target === 'window' ? g : g.document;
      const event = new Event(r.type, { bubbles: r.type === 'DOMContentLoaded', target: g.document, currentTarget: target });
      if (typeof r.fn === 'function') r.fn.call(target, event);
      else if (r.fn && typeof r.fn.handleEvent === 'function') r.fn.handleEvent(event);
    },
    cdn(names) {
      for (const n of names) {
        if (!Object.prototype.hasOwnProperty.call(cdnStandIns, n)) {
          throw new Error('the stub has no stand-in for the CDN global ' + n + ': add one to cdnStandIns in STUB_JS');
        }
        g[n] = cdnStandIns[n];
      }
    },
  };
})()
"""

# ---------------------------------------------------------------------------
# The driver: both passes over the page it is given, one JSON line out.
# ---------------------------------------------------------------------------

DRIVER_JS = r"""
'use strict';
const vm = require('vm');
const fs = require('fs');

const page = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const scripts = page.scripts || [];
const tick = () => new Promise((resolve) => setImmediate(resolve));
// The definer past the last script: the DOMContentLoaded and load handlers.
const HANDLERS = '__HANDLERS__';
const named = (i) => (i < scripts.length ? scripts[i].name : HANDLERS);
// Runs nothing, so a microtask queued by a context function the driver
// called (a handler, a timer) runs now: a vm context with microtaskMode
// 'afterEvaluate' runs its microtasks only after code it evaluates.
const CHECKPOINT = new vm.Script('void 0', { filename: 'load-order-checkpoint.js' });

function quietConsole() {
  const out = {};
  for (const k of ['log', 'info', 'warn', 'error', 'debug', 'trace', 'dir', 'dirxml', 'table', 'group',
                   'groupCollapsed', 'groupEnd', 'time', 'timeEnd', 'timeLog', 'count', 'countReset',
                   'assert', 'clear']) out[k] = () => {};
  return out;
}

// A vm context has only the language's own built-ins: these few come from
// node, everything else browser-like from the stub. Promise callbacks run
// when each script ends, as at the browser's microtask checkpoint.
function freshContext() {
  const sandbox = { console: quietConsole(), URL, URLSearchParams, TextEncoder, TextDecoder, structuredClone, atob, btoa };
  const ctx = vm.createContext(sandbox, { microtaskMode: 'afterEvaluate' });
  const stub = vm.runInContext(page.stub, ctx, { filename: 'load-order-stub.js' });
  if (page.dom) stub.setPage(page.dom);
  return { sandbox, ctx, stub };
}

const sources = scripts.map((s) => {
  if (s.kind === 'inline') return s.code;
  if (s.kind !== 'file') return null;
  try { return fs.readFileSync(s.file, 'utf8'); } catch (e) { return { missing: String((e && e.code) || e) }; }
});

const PAGE_FILES = new Set(scripts.map((s) => s.filename || s.name));
const frameFile = (frame) => { const m = /\(?([^()]+?):(\d+):(\d+)\)?$/.exec(frame); return m ? m[1] : ''; };
const framesOf = (stack) => String(stack || '').split('\n').filter((l) => /^\s+at /.test(l)).map((l) => l.trim().slice(3));
// The first frame in the page's own code (not the stub, the driver or node).
const pageFrame = (frames) => frames.find((f) => PAGE_FILES.has(frameFile(f))) || '';
function describe(e, phase) {
  const isObject = e !== null && (typeof e === 'object' || typeof e === 'function');
  const message = isObject && 'message' in e ? `${e.name || 'Error'}: ${e.message}` : `threw ${String(e)}`;
  const stack = String((isObject && e.stack) || '');
  const frames = framesOf(stack);
  // A syntax error's stack starts "file:line", over the line and a caret.
  const first = stack.split('\n')[0];
  const at = (phase === 'compile' && /:\d+$/.test(first) ? first : '') || pageFrame(frames) || frames[0] || '';
  return { message, at, stack: frames.slice(0, 5) };
}

let current = -1;     // the script running now; passes 2 and 3 charge every read to it
let inTimer = false;  // running one of its zero-delay timers
let sink = null;      // where a promise rejected now is filed: { list, script, phase }
process.on('unhandledRejection', (reason) => {
  if (sink) sink.list.push(Object.assign({ script: sink.script, phase: sink.phase }, describe(reason, 'promise')));
});

function runOne(env, i, errors) {
  const s = scripts[i];
  const src = sources[i];
  const fail = (phase, e) => errors.push(Object.assign({ script: s.name, phase }, describe(e, phase)));
  if (s.kind === 'cdn') { try { env.stub.cdn(s.globals); } catch (e) { fail('run', e); } return; }
  if (src && typeof src === 'object') {
    errors.push({ script: s.name, phase: 'read', message: `not on disk (${src.missing})`, at: s.where || s.file, stack: [] });
    return;
  }
  let compiled;
  try {
    compiled = new vm.Script(src, { filename: s.filename || s.name, lineOffset: s.lineOffset || 0, columnOffset: s.columnOffset || 0 });
  } catch (e) { fail('compile', e); return; }
  try { compiled.runInContext(env.ctx); } catch (e) { fail('run', e); }
}

// Loads script i over the page parsed above its tag, waits a turn so a
// promise it rejected is reported while it is still the script charged, then
// runs the zero-delay timers it queued. between(), if given, runs before
// those timers (pass 1 files there what the script itself defined).
// Loads script i: its code, the microtasks it queued, then its zero-delay timers;
// or, with keepTimers, hands its zero-delay timers back unrun (pass 3 runs them
// once the next script has loaded, run_late).
async function load(env, i, errors, diagnostics, between, keepTimers) {
  current = i;
  sink = { list: errors, script: scripts[i].name, phase: 'promise' };
  env.stub.running(scripts[i].name);
  env.stub.parsed(scripts[i].dom_at);  // the page above its tag
  runOne(env, i, errors);
  await tick();
  if (between) between();
  const kept = keepTimers ? env.stub.takeTimers() : null;
  if (!keepTimers) await fireTimers(env, diagnostics, () => scripts[i].name);
  current = -1;
  sink = null;
  return kept;
}

// Runs the zero-delay timers script i queued, charged to it, once a later
// script has loaded (pass 3): each a timer of its own (inTimer), with the
// rounds of the ones they queue. A throw in one goes into diagnostics
// (diagnostics_pass3): a failure when the first pass saw none from that
// script's timers (the end check of Group 68, B9: they were thrown away).
async function runLate(env, i, timers, diagnostics) {
  current = i;
  await fireTimers(env, diagnostics, () => scripts[i].name, undefined, timers);
  current = -1;
  sink = null;
}

const TIMER_ROUNDS = 3;  // the zero-delay timers queued so far, then two rounds of the ones they queue
const TIMER_CAP = 100;   // timers run at a time, at most
// Runs the zero-delay timers queued so far: a script's own, as a browser may
// before the next script loads (each charged to that script, with the
// microtasks it queues), or those an event's handlers queued, once they have
// all run. what(t) names a timer, for a throw in it and for what it queues;
// a throw in one is a diagnostic, not a load error. done(name), if given, is
// told each one's name once it and its microtasks have run. first, if given,
// is the first round's batch (timers taken earlier), in place of the queue.
async function fireTimers(env, diagnostics, what, done, first) {
  let fired = 0;
  for (let round = 0; round < TIMER_ROUNDS; round++) {
    const batch = round === 0 && first ? first : env.stub.takeTimers();
    if (!batch.length) break;
    for (const t of batch.slice(0, TIMER_CAP - fired)) {
      fired += 1;
      const name = what(t);
      sink = { list: diagnostics, script: name, phase: 'timer' };
      env.stub.running(name);
      inTimer = true;
      try { t.fn.apply(undefined, t.args); } catch (e) {
        diagnostics.push(Object.assign({ script: name, phase: 'timer' }, describe(e, 'run')));
      }
      CHECKPOINT.runInContext(env.ctx);
      inTimer = false;
      await tick();  // so a promise it rejected is filed under it
      if (done) done(name);
    }
  }
  env.stub.takeTimers();  // past the caps: never run
}

function ownValues(obj) {
  const m = new Map();
  for (const k of Object.getOwnPropertyNames(obj)) {
    const d = Object.getOwnPropertyDescriptor(obj, k);
    m.set(k, d ? ('value' in d ? d.value : d.get) : undefined);  // never runs a getter
  }
  return m;
}

const RESERVED = new Set((
  'break case catch class const continue debugger default delete do else enum export extends false finally for ' +
  'function if import in instanceof new null return super switch this throw true try typeof var void while with ' +
  'yield let static implements interface package private protected public await arguments eval undefined NaN Infinity'
).split(' '));
// The names V8 is asked about (resolvable below): every name a const / let /
// class at the source's top level declares. Each declarator of a statement
// (`let a = 1, b = 2;`), every name in a destructuring pattern (a default
// value's names with them: an extra name costs only a probe), and a class's
// name. The source is read as tokens, so a comma or bracket inside a string,
// template literal (its ${...} too), comment or regular expression starts no
// declarator. Where the scan can still go wrong, a later declarator is missed:
// a '/' is taken for a regular expression only where an expression may start
// (after a punctuator other than ) ] }, or a keyword such as return: the usual
// rule of thumb); a line break ends a declaration unless the line before it
// ends, or the next begins, with an operator, a comma or a bracket (automatic
// semicolon insertion, roughly); a declaration is followed for at most
// MAX_DECLARATION_TOKENS tokens; and only plain ASCII names are taken.
const MAX_DECLARATION_TOKENS = 20000;
const REGEX_AFTER_WORD = new Set(['return', 'typeof', 'instanceof', 'in', 'of', 'new', 'delete', 'void', 'throw',
                                  'case', 'do', 'else', 'yield', 'await']);
const isIdStart = (c) => (c >= 97 && c <= 122) || (c >= 65 && c <= 90) || c === 36 || c === 95 || c > 127;
const isIdPart = (c) => isIdStart(c) || (c >= 48 && c <= 57);
const isLineBreak = (c) => c === 10 || c === 13 || c === 0x2028 || c === 0x2029;
const isBlank = (c) => c === 32 || c === 9 || c === 11 || c === 12 || c === 0xa0 || c === 0xfeff;
// Reads src from i as tokens ({t: 'id' | 'p' (one punctuator character) |
// 'lit', v, nl: a line break before it, s / e: where it starts and ends in
// src}) into toks (null: only skip them), to the end, or with closeBrace to
// just past the } that closes a ${. Returns where it stopped.
function lexInto(src, i, toks, closeBrace) {
  const n = src.length;
  let depth = 0;
  let nl = false;
  let prev = null;
  const push = (t, v, s, e) => { prev = { t, v, nl, s, e }; if (toks) toks.push(prev); nl = false; };
  while (i < n) {
    const c = src.charCodeAt(i);
    const s = i;
    if (isLineBreak(c)) { nl = true; i += 1; continue; }
    if (isBlank(c)) { i += 1; continue; }
    if (c === 47) {  // '/'
      const d = src.charCodeAt(i + 1);
      if (d === 47) { while (i < n && !isLineBreak(src.charCodeAt(i))) i += 1; continue; }
      if (d === 42) {
        const close = src.indexOf('*/', i + 2);
        const end = close < 0 ? n : close + 2;
        for (let j = i; j < end; j++) if (isLineBreak(src.charCodeAt(j))) { nl = true; break; }
        i = end;
        continue;
      }
      if (!prev || (prev.t === 'p' && !')]}'.includes(prev.v)) || (prev.t === 'id' && REGEX_AFTER_WORD.has(prev.v))) {
        i = skipRegex(src, i);
        push('lit', '', s, i);
        continue;
      }
    }
    if (c === 39 || c === 34) { i = skipQuoted(src, i); push('lit', '', s, i); continue; }
    if (c === 96) { i = skipTemplate(src, i); push('lit', '', s, i); continue; }
    if (isIdStart(c)) {
      let j = i + 1;
      while (j < n && isIdPart(src.charCodeAt(j))) j += 1;
      push('id', src.slice(i, j), s, j);
      i = j;
      continue;
    }
    if (c >= 48 && c <= 57) {
      let j = i + 1;
      while (j < n && (isIdPart(src.charCodeAt(j)) || src.charCodeAt(j) === 46)) j += 1;
      push('lit', '', s, j);
      i = j;
      continue;
    }
    if (closeBrace) {
      if (c === 123) depth += 1;
      else if (c === 125 && depth-- === 0) return i + 1;
    }
    push('p', src[i], s, i + 1);
    i += 1;
  }
  return n;
}
function skipQuoted(src, i) {
  const q = src.charCodeAt(i);
  for (let j = i + 1; j < src.length; j++) {
    const c = src.charCodeAt(j);
    if (c === 92) { j += 1; continue; }
    if (c === q) return j + 1;
    if (c === 10 || c === 13) return j;  // never closed: its line ends it
  }
  return src.length;
}
function skipTemplate(src, i) {
  for (let j = i + 1; j < src.length; j++) {
    const c = src.charCodeAt(j);
    if (c === 92) { j += 1; continue; }
    if (c === 96) return j + 1;
    if (c === 36 && src.charCodeAt(j + 1) === 123) j = lexInto(src, j + 2, null, true) - 1;
  }
  return src.length;
}
function skipRegex(src, i) {
  let inClass = false;
  for (let j = i + 1; j < src.length; j++) {
    const c = src.charCodeAt(j);
    if (c === 92) { j += 1; continue; }
    if (c === 10 || c === 13) return j;  // no closing '/' on its line: not one after all
    if (inClass) { if (c === 93) inClass = false; continue; }
    if (c === 91) { inClass = true; continue; }
    if (c === 47) { j += 1; while (j < src.length && isIdPart(src.charCodeAt(j))) j += 1; return j; }
  }
  return src.length;
}
// After these a line break doesn't end a declaration, nor before these: the
// expression goes on.
const GOES_ON_AFTER = new Set([',', '=', '+', '-', '*', '/', '%', '&', '|', '^', '!', '~', '?', ':', '<', '>', '.', '(', '[', '{']);
const GOES_ON_BEFORE = new Set([',', '=', '+', '-', '*', '/', '%', '&', '|', '^', '?', ':', '<', '>', '.', '(', '[', ')', ']', '}']);
// The names a const / let starting at toks[k] declares, one per declarator.
// Returns where its statement ends in the source (just past its last token,
// its ';' included), or -1 when it is not a declaration.
function declarators(toks, k, add) {
  let depth = 0;
  let binding = true;  // the next token starts a declarator
  const stop = Math.min(toks.length, k + MAX_DECLARATION_TOKENS);
  for (; k < stop; k++) {
    const t = toks[k];
    if (binding) {
      binding = false;
      if (t.t === 'id') { add(t.v); continue; }
      if (t.t === 'p' && (t.v === '[' || t.v === '{')) {  // a destructuring pattern: every name in it
        for (let d = 0; k < stop; k++) {
          const u = toks[k];
          if (u.t === 'p' && '([{'.includes(u.v)) d += 1;
          else if (u.t === 'p' && ')]}'.includes(u.v)) { if (--d === 0) break; }
          else if (u.t === 'id') add(u.v);
        }
        continue;
      }
      return -1;  // not a declaration (`let` as a name)
    }
    if (t.nl && depth === 0) {
      const p = toks[k - 1];
      if (!(p.t === 'p' && GOES_ON_AFTER.has(p.v)) && !(t.t === 'p' && GOES_ON_BEFORE.has(t.v))) return p.e;
    }
    if (t.t !== 'p') continue;
    if ('([{'.includes(t.v)) depth += 1;
    else if (')]}'.includes(t.v)) { if (--depth < 0) return toks[k - 1].e; }
    else if (depth === 0 && t.v === ';') return t.e;
    else if (depth === 0 && t.v === ',') binding = true;
  }
  return toks[Math.min(k, toks.length) - 1].e;
}
// Only a declaration outside every bracket can be top-level, so only those
// are probed (probing every name declared anywhere took most of a load).
// If the script's brackets don't balance as read, the scan has misread
// something, and every declaration's names are probed instead. Also notes
// where the const / let statement declaring each top-level name starts and
// ends in the source (spans: name -> [start, end)), so a script's own read of
// a name can be placed inside its declaration or not (none when unbalanced).
function declarations(src) {
  const top = new Set();
  const all = new Set();
  const spans = new Map();
  const ok = (n) => /^[A-Za-z_$][\w$]*$/.test(n) && !RESERVED.has(n) && !n.startsWith('__fccProbe');
  const toks = [];
  lexInto(src, 0, toks, false);
  const open = [];  // the brackets open here, innermost last
  let balanced = true;
  for (let k = 0; k < toks.length; k++) {
    const t = toks[k];
    if (t.t === 'p') {
      const closes = ')]}'.indexOf(t.v);
      if ('([{'.includes(t.v)) open.push(t.v);
      else if (closes >= 0 && open.pop() !== '([{'[closes]) balanced = false;
      continue;
    }
    if (t.t !== 'id' || (t.v !== 'const' && t.v !== 'let' && t.v !== 'class')) continue;
    const before = toks[k - 1];
    if (before && before.t === 'p' && before.v === '.') continue;  // a property named so
    const atTop = open.length === 0;
    const names = [];
    const add = (n) => { if (ok(n)) { all.add(n); if (atTop) { top.add(n); names.push(n); } } };
    if (t.v === 'class') {
      const next = toks[k + 1];
      if (next && next.t === 'id' && next.v !== 'extends') add(next.v);
      continue;
    }
    const end = declarators(toks, k + 1, add);
    if (end >= 0) for (const n of names) if (!spans.has(n)) spans.set(n, [t.s, end]);
  }
  const sure = balanced && open.length === 0;
  return { names: sure ? top : all, spans: sure ? spans : new Map() };
}
const declaredNames = (src) => declarations(src).names;
function probe(env, names, test) {
  const run = (list) => vm.runInContext('(() => { const __fccProbeFound = [];\n' +
    list.map((n) => `try { if (${test(n)}) __fccProbeFound.push(${JSON.stringify(n)}); } catch (__fccProbeErr) {}`).join('\n') +
    '\nreturn __fccProbeFound; })()', env.ctx, { filename: 'load-order-probe.js' });
  if (!names.length) return new Set();
  try { return new Set(run(names)); } catch (e) {
    const found = new Set();
    for (const n of names) { try { for (const f of run([n])) found.add(f); } catch (e2) { /* not a name to read bare */ } }
    return found;
  }
}
// The names a bare read resolves now, other than window's own properties
// (counted another way; reading one could run a getter).
const resolvable = (env, names) =>
  probe(env, [...names].filter((n) => !Object.prototype.hasOwnProperty.call(env.sandbox, n)), (n) => `(${n}, true)`);
// The stub's names that a top-level const / let / class now shadows.
const shadowed = (env, names) =>
  probe(env, [...names].filter((n) => Object.prototype.hasOwnProperty.call(env.sandbox, n)),
        (n) => `!Object.is(${n}, globalThis[${JSON.stringify(n)}])`);

// Pass 1: which script first defines each name.
async function pass1() {
  const env = freshContext();
  const errors = [];
  const diagnostics = [];  // throws the stub can't vouch for: in a zero-delay timer or a DOMContentLoaded / load handler
  const definers = new Map();
  const lexical = new Set();
  const onWindowLater = new Map();  // a top-level const / let name a later script also sets on window
  const handlerOf = new Map();      // a name the handlers put on window -> the handler that did
  const timerNames = new Set();     // a name only its definer's zero-delay timers put on window
  const stubNames = new Set(Object.getOwnPropertyNames(env.sandbox));
  const overlaps = [];
  const overlapping = new Set();
  // Files the window names that appeared between two snapshots under definer
  // i; returns the ones it filed.
  const fileNew = (before, after, i) => {
    const filed = [];
    for (const [name, value] of after) {
      if (!before.has(name)) {
        if (!definers.has(name)) { definers.set(name, i); filed.push(name); }
        else if (lexical.has(name) && !onWindowLater.has(name)) { onWindowLater.set(name, i); filed.push(name); }
      } else if (stubNames.has(name) && !Object.is(before.get(name), value) && !overlapping.has(name)) {
        overlapping.add(name);
        overlaps.push({ name, script: named(i), how: 'sets it on window' });
      }
    }
    return filed;
  };
  const spans = [];  // per script: where each top-level const / let name's declaration is
  let before = ownValues(env.sandbox);
  for (let i = 0; i < scripts.length; i++) {
    const src = sources[i];
    const declared = typeof src === 'string' ? declarations(src) : { names: new Set(), spans: new Map() };
    const names = declared.names;
    spans.push(declared.spans);
    const resolvedBefore = resolvable(env, names);
    // What the script and its promise callbacks defined, then what only its
    // zero-delay timers did: those names are judged as filed after the next
    // script (the main loop below).
    await load(env, i, errors, diagnostics, () => {
      const loaded = ownValues(env.sandbox);
      fileNew(before, loaded, i);
      before = loaded;
    });
    const after = ownValues(env.sandbox);
    for (const name of fileNew(before, after, i)) if (definers.get(name) === i) timerNames.add(name);
    for (const name of resolvable(env, names)) {
      if (!resolvedBefore.has(name) && !definers.has(name)) { definers.set(name, i); lexical.add(name); }
    }
    for (const name of shadowed(env, names)) {
      if (!overlapping.has(name)) {
        overlapping.add(name);
        overlaps.push({ name, script: scripts[i].name, how: 'declares it as a top-level const / let / class' });
      }
    }
    before = after;
  }
  // The DOMContentLoaded handlers, then the load ones, as the browser fires
  // them once every script has loaded, each event's followed by the
  // zero-delay timers its handlers queued: one task runs every listener of
  // an event, so such a timer runs once they all have (and, in the order a
  // browser most likely takes, before load). A name only they define is
  // defined after every script (definer HANDLERS, past the last), and
  // handlerOf names the handler, or the timer and the handler that queued
  // it. A throw in one is a diagnostic, not a load error (a browser would
  // run it against the page it then has), and what it defined before it
  // threw stays; the page's own test requires none.
  const H = scripts.length;
  const fileHandlers = (by) => {
    const after = ownValues(env.sandbox);
    for (const name of fileNew(before, after, H)) handlerOf.set(name, by);
    before = after;
  };
  const queuedBy = (t) => (String(t.by).startsWith('a zero-delay timer') ? t.by : `a zero-delay timer queued by ${t.by}`);
  env.stub.parsedAll();  // the whole page is parsed by DOMContentLoaded
  for (const [state, type] of [['interactive', 'DOMContentLoaded'], ['complete', 'load']]) {
    env.stub.readyState(state);
    for (const r of env.stub.readyListeners(type)) {
      if (r.removed) continue;
      const where = `the ${type} handler added at ${pageFrame(framesOf(r.stack)) || r.by}`;
      env.stub.running(where);
      sink = { list: diagnostics, script: where, phase: 'handler' };
      try { env.stub.fire(r); } catch (e) { diagnostics.push(Object.assign({ script: where, phase: 'handler' }, describe(e, 'run'))); }
      CHECKPOINT.runInContext(env.ctx);
      await tick();
      sink = null;
      fileHandlers(where);
    }
    await fireTimers(env, diagnostics, queuedBy, fileHandlers);
    sink = null;
  }
  return { errors, diagnostics, definers, lexical, onWindowLater, handlerOf, overlaps, spans, timerNames };
}

// Passes 2 and 3: every defined name planted on window, each read charged to
// the script running when it happens, with the line it was read at. A
// script's read of a name it defines itself also keeps the outermost frame of
// the page's own code under it (the whole stack is taken for those), which
// says whether the read was made while the statement declaring the name ran.
// The first write of a name makes it a plain property, whoever writes it.
// Pass 2 runs each script's zero-delay timers once it has loaded, as pass 1
// does; pass 3 runs them only once the next script has loaded too (late), as
// a browser may when that script was fetched ahead, so the next script reads
// a name only such a timer defines before the timer sets it, and a value
// both set is whatever that order leaves (the check of the review's fixes,
// K3: pass 2 ran the timers early and held the value they set from the next
// script, then dropped it when that script set the name itself, so a
// namespace both made with `X = X || {}` lost the timer's members). Group
// 68's review, E1: the next script's own write was held too, so it read back
// undefined and threw; a write is its writer's in either order.
async function plantedPass(definers, late) {
  const env = freshContext();
  const errors = [];
  const reads = [];
  for (const [name] of definers) {
    if (Object.prototype.hasOwnProperty.call(env.sandbox, name)) continue;
    Object.defineProperty(env.sandbox, name, {
      configurable: true, enumerable: false,
      get() {
        if (current < 0) return undefined;
        const own = definers.get(name) === current;
        const limit = Error.stackTraceLimit;
        if (own) Error.stackTraceLimit = Infinity;
        const frames = framesOf(new Error().stack).filter((f) => PAGE_FILES.has(frameFile(f)));
        Error.stackTraceLimit = limit;
        reads.push([name, current, frames[0] || '', inTimer, own ? frames[frames.length - 1] || '' : '']);
        return undefined;
      },
      set(value) {
        Object.defineProperty(env.sandbox, name, { value, writable: true, configurable: true, enumerable: true });
      },
    });
  }
  let waiting = null;  // pass 3: the timers the script before queued
  const diagnostics = [];  // pass 3: its late timers' throws
  for (let i = 0; i < scripts.length; i++) {
    const kept = await load(env, i, errors, [], undefined, late);
    if (waiting) await runLate(env, waiting[0], waiting[1], diagnostics);
    waiting = late ? [i, kept] : null;
  }
  if (waiting) await runLate(env, waiting[0], waiting[1], diagnostics);
  return { errors, reads, diagnostics };
}

// Where offset `at` of script s's source is in its stack frames: the line
// (lineOffset added) and the column, both from 1 (columnOffset added on its
// first line only, as V8 does).
function lineCol(src, at, s) {
  let line = 0;
  let start = 0;
  for (let j = 0; j < at; j++) {
    const c = src.charCodeAt(j);
    if (c === 10 || c === 0x2028 || c === 0x2029 || (c === 13 && src.charCodeAt(j + 1) !== 10)) { line += 1; start = j + 1; }
  }
  return [line + 1 + (s.lineOffset || 0), at - start + 1 + (line === 0 ? (s.columnOffset || 0) : 0)];
}
// Whether a read of name by script i was made while the top-level statement
// declaring it ran: the read wasn't made in a timer, and the outermost frame
// of the page's own code under it (the script's top-level code) sits inside
// that statement. So `const { X } = window;`, `let X = window.X || null;` and
// `const X = (() => window.X)();` are; `X();` on a later line, calling a
// function the declaration made, and a read on a later line are not.
function inItsDeclaration(spans, i, name, outer, timer) {
  const s = scripts[i];
  const src = sources[i];
  const span = spans[i] && spans[i].get(name);
  const m = /\(?([^()]+?):(\d+):(\d+)\)?$/.exec(outer || '');
  if (timer || !span || !m || typeof src !== 'string' || m[1] !== (s.filename || s.name)) return false;
  const at = [Number(m[2]), Number(m[3])];
  const before = (a, b) => a[0] < b[0] || (a[0] === b[0] && a[1] < b[1]);
  return !before(at, lineCol(src, span[0], s)) && before(at, lineCol(src, span[1], s));
}

(async () => {
  if (page.declared) {  // the declaration scan alone, on the sources given (its own test)
    console.log('__RESULT_MARK__' + JSON.stringify(page.declared.map((src) => [...declaredNames(src)].sort())));
    return;
  }
  const one = await pass1();
  const two = await plantedPass(one.definers, false);
  const three = await plantedPass(one.definers, true);
  const early = [];
  const late = [];
  const seen = new Set();
  let selfReads = 0;
  for (const [name, reader, at, timer, outer] of [...two.reads, ...three.reads]) {
    let definer = one.definers.get(name);
    let lexical = one.lexical.has(name);
    // A name only a zero-delay timer of its definer defined (Group 68.10): a
    // browser runs that timer once the definer has loaded, and may run it
    // only once the next script has loaded too (one fetched ahead runs
    // without a wait), so a read by the definer's own load-time code or by
    // the next script's is early. The next script's own zero-delay timers run
    // after its definer's (they run in the order queued), and the definer's
    // other timers count as its own reads.
    if (one.timerNames.has(name) && !timer && (reader === definer || reader === definer + 1)) {
      const key = reader + ' ' + name;
      if (!seen.has(key)) {
        seen.add(key);
        early.push({ reader: named(reader), name, definer: named(definer), lexical: false, alias: false,
                     taken: false, own: reader === definer, at, timer, handler: '',
                     queued: reader === definer ? 'own' : 'next' });
      }
      continue;
    }
    const own = reader === definer;
    let alias = false;
    let taken = false;
    if (own) {
      // A script reading a name it defines on window reads its own name.
      // One it declares as a top-level const / let / class is different: its
      // bare reads hit its own binding, so a read that reaches the planted
      // name is a window.X read, and X is never a window property unless a
      // later script sets it there. With no such script, the read is always
      // undefined: a late read below (reader === definer). With one, it is
      // early against that script, and if it was made while X's declaration
      // ran, that declaration took an alias of window.X, undefined when taken
      // (`const { X } = window;`).
      if (!lexical) { selfReads += 1; continue; }
      const setter = one.onWindowLater.get(name);
      if (setter !== undefined) {
        if (reader >= setter) { selfReads += 1; continue; }
        definer = setter;
        lexical = false;
        alias = true;
        taken = inItsDeclaration(one.spans, reader, name, outer, timer);
      }
    }
    // Past its definer, a planted name is read only off window, and only one
    // that is a top-level const / let / class there is still planted. If a
    // later script sets it on window, the read is early against that script.
    if (reader > definer) {
      if (!lexical) continue;
      const setter = one.onWindowLater.get(name);
      if (setter !== undefined) {
        if (reader >= setter) { selfReads += 1; continue; }
        definer = setter;
        lexical = false;
      }
    }
    const key = reader + ' ' + name;
    if (seen.has(key)) continue;
    seen.add(key);
    const read = { reader: named(reader), name, definer: named(definer), lexical, alias, taken, own, at, timer,
                   handler: definer === scripts.length ? (one.handlerOf.get(name) || '') : '',
                   queued: one.timerNames.has(name) ? 'earlier' : '' };
    (reader < definer ? early : late).push(read);
  }
  const definers = {};
  for (const [name, i] of one.definers) definers[name] = named(i);
  console.log('__RESULT_MARK__' + JSON.stringify({
    order: scripts.map((s) => s.name),
    errors: one.errors,
    errors_pass2: two.errors,
    errors_pass3: three.errors,
    diagnostics_pass3: three.diagnostics,
    diagnostics: one.diagnostics,
    early_reads: early,
    late_reads: late,
    reads_recorded: two.reads.length + three.reads.length,
    self_reads: selfReads,
    definers,
    lexical: [...one.lexical],
    handler_definers: Object.fromEntries(one.handlerOf),
    timer_names: [...one.timerNames].sort(),
    stub_overlaps: one.overlaps,
  }));
})().catch((e) => { console.error((e && e.stack) || e); process.exitCode = 3; });
""".replace("__RESULT_MARK__", RESULT_MARK).replace("__HANDLERS__", HANDLERS)


def _run_driver(payload: dict, work: Path, label: str):
    if NODE is None:
        pytest.skip(NODE_SKIP)
    page = work / f"{label}.json"
    page.write_text(json.dumps(payload), encoding="utf-8")
    driver = work / "load_order_driver.js"
    driver.write_text(DRIVER_JS, encoding="utf-8")
    proc = subprocess.run([NODE, str(driver), str(page)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith(RESULT_MARK)]
    assert proc.returncode == 0 and lines, (
        f"the load-order driver failed (rc={proc.returncode})\n"
        f"stdout:\n{proc.stdout[-4000:]}\nstderr:\n{proc.stderr[-4000:]}")
    return json.loads(lines[-1][len(RESULT_MARK):])


def run_page(scripts: list, work: Path, label: str, stub: str = STUB_JS) -> dict:
    """Loads `scripts` in order under node, both passes, and returns the driver's result."""
    doms = {id(s["dom"]): s["dom"] for s in scripts if s.get("dom") is not None}
    assert len(doms) <= 1, "these scripts come from more than one page (read_page_scripts): run one page at a time"
    return _run_driver({"stub": stub, "dom": next(iter(doms.values()), None),
                        "scripts": [{k: v for k, v in s.items() if k != "dom"} for s in scripts]}, work, label)


def declared_names(sources: list, work: Path) -> list:
    """For each source, the names the declaration scan (DRIVER_JS's declaredNames) lists."""
    return _run_driver({"stub": STUB_JS, "declared": sources}, work, "declared-names")


# ---------------------------------------------------------------------------
# What a failure says
# ---------------------------------------------------------------------------

_PHASES = {"compile": "a syntax error", "run": "an error while it loads",
           "promise": "an error in a promise callback while it loads"}


def _at(read: dict) -> str:
    return f" (at {read['at']})" if read.get("at") else ""


def load_error_problems(result: dict) -> list:
    out = []
    for e in result["errors"]:
        if e["phase"] == "read":
            out.append(f"  - {e['script']} (a missing file): {e['at']} loads it, but it is not on disk.")
            continue
        text = f"  - {e['script']} ({_PHASES.get(e['phase'], e['phase'])}): {e['message']}"
        if e.get("at"):
            text += f"\n      at {e['at']}"
        out.append(text)
    return out


def early_read_problems(result: dict, allowed: dict) -> list:
    out = []
    for r in result["early_reads"]:
        if (r["reader"], r["name"]) in allowed:
            continue
        name, reader, definer = r["name"], r["reader"], r["definer"]
        if r.get("queued") == "own":  # only a zero-delay timer the reader queues defines it
            text = (f"  - {reader} reads {name} while it loads{_at(r)}, but only a zero-delay timer it queues "
                    f"defines {name}, and that timer runs once it has loaded. Define {name} outside the timer, "
                    f"or read it later (on DOMContentLoaded, or in a handler).")
        elif r.get("queued") == "next":  # only a zero-delay timer the script before it queues defines it
            text = (f"  - {reader} reads {name} while it loads{_at(r)}, but only a zero-delay timer {definer} "
                    f"queues defines {name}, and a browser may run that timer only once {reader} has loaded "
                    f"too (a script fetched ahead runs without a wait). Define {name} while {definer} loads, "
                    f"outside the timer, or read it later (on DOMContentLoaded, or in a handler).")
        elif r.get("alias"):  # the reader declares the name itself, so the read reached it off window
            text = f"  - {reader} reads window.{name} while it loads{_at(r)}, but {definer} sets window.{name} later."
        elif r.get("queued"):  # defined later, by a zero-delay timer its definer queues
            text = (f"  - {reader} reads {name} while it loads{_at(r)}, but {name} is defined later, by a "
                    f"zero-delay timer {definer} queues.")
        else:
            text = f"  - {reader} reads {name} while it loads{_at(r)}, but {name} is defined later, by {definer}."
        if r.get("handler"):  # (before any note: it replaces the sentence's full stop)
            text = (f"{text[:-1]}: {r['handler']} sets it, and those handlers run once every script has loaded. "
                    f"Define {name} while its script loads, outside the handler, or read it only once the "
                    f"handlers have run.")
        if r.get("timer"):
            text += (" (In a zero-delay timer it queued: a browser may run that while it waits for a later "
                     "script, so a timer is no fix.)")
        ran = "those handlers have run" if r.get("handler") else f"{definer} has run"
        if r.get("alias") and r.get("taken"):
            text += (f" ({reader} declares {name} itself, as a top-level const / let taken from window.{name} "
                     f"while that declaration runs: the alias is undefined when it is taken. Read "
                     f"window.{name} where it is used instead, or take it from window only once {ran}.)")
        elif r.get("alias"):
            text += (f" ({reader} declares {name} itself and reads window.{name} before {definer} sets it, so "
                     f"that read is undefined: read window.{name} only once {ran}, or, where {name} holds the "
                     f"script's own value (not a copy of window.{name}), read the bare {name}.)")
        if r["lexical"]:
            text += (f" (If that read is window.{r['name']}, loading earlier won't help: {r['name']} is a "
                     f"top-level const / let / class there, never a window property. Read it bare, or have "
                     f"{r['definer']} also set window.{r['name']}.)")
        out.append(text)
    return out


def late_timer_problems(result: dict) -> list:
    """The scripts that throw while they load only in the third pass, which runs
    each script's zero-delay timers once the next script has loaded, as a
    browser may: a name only a zero-delay timer of the script before defines is
    still undefined while they load (Group 68's review, E1: nothing read these
    throws, and each one stops its script, so every read it would make after
    the throw went unjudged). A script that throws in the first pass is
    reported there. The second pass's throws are no failure: it runs the
    timers as the first pass does (the check of the review's fixes, K3: they
    were read from a second pass that emulated the late order, and a correct
    page could throw there). A zero-delay timer that throws there and didn't
    in the first pass is one too: the next script changed what it relies on
    (a namespace it calls into, replaced), and every name it would set after
    the throw goes unjudged (the end check of Group 68, B9: the third pass threw
    its timers' throws away)."""
    first = {e["script"] for e in result["errors"]}
    out = []
    timed = {d["script"] for d in result.get("diagnostics", []) if d.get("phase") == "timer"}
    for d in result.get("diagnostics_pass3", []):
        if d.get("phase") != "timer" or d["script"] in timed:
            continue
        text = (f"  - a zero-delay timer {d['script']} queued while it loaded throws when it runs only once "
                f"the next script has loaded, as a browser may (in the other order it didn't: the next script "
                f"changes what it relies on): {d['message']}")
        if d.get("at"):
            text += f"\n      at {d['at']}"
        out.append(text)
    for e in result.get("errors_pass3", []):
        if e["script"] in first:
            continue
        names = sorted({r["name"] for r in result["early_reads"]
                        if r["reader"] == e["script"] and r.get("queued") == "next"})
        late = (f" ({', '.join(names)}: only a zero-delay timer of the script before it defines "
                f"{'them' if len(names) > 1 else 'it'})" if names else "")
        text = (f"  - {e['script']} throws while it loads when the script before it runs its zero-delay "
                f"timers only once it has loaded, as a browser may{late}: {e['message']}")
        if e.get("at"):
            text += f"\n      at {e['at']}"
        out.append(text)
    return out


def diagnostic_problems(result: dict) -> list:
    """The throws in the run's diagnostics: a DOMContentLoaded / load handler
    or a zero-delay timer (a script's, or one a handler queued) that stopped
    part way."""
    out = []
    for d in result.get("diagnostics", []):
        where = d["script"]
        if d["phase"] == "timer" and not where.startswith("a zero-delay timer"):
            where = f"a zero-delay timer {where} queued while it loaded"
        text = f"  - {where} threw: {d['message']}"
        if d.get("at"):
            text += f"\n      at {d['at']}"
        out.append(text)
    return out


# What a throw in a handler or a zero-delay timer costs, and what to do.
_UNJUDGED = (
    "Until each runs to its end, every name it sets after the throwing line goes unjudged: it never enters the "
    "definer map, so a load-time read of it is never reported. Most often the stub lacks a browser API the code "
    "uses (an undefined property of window, document or an element): add a plain stand-in for it that does "
    "nothing to STUB_JS in tests/test_load_order_canary_js.py, never one for an FCC name. A null from a query of "
    "an element only code the stub never runs would build (a fetch answer, a delayed timer), of anything under "
    "the dummy the stub answers for an id no template or script holds or a selector it can't read (it holds only "
    "what a script put in it), or of HTML the stub's plain reader builds otherwise than a browser, is a limit of "
    "the stub: teach STUB_JS to build it rather than change the handler for the canary. If it would throw in a "
    "browser too, it is a real error: fix the handler or timer.")


def _thrown(result: dict) -> str:
    """For a message about a name a handler defines: what threw in this run."""
    problems = diagnostic_problems(result)
    if not problems:
        return "No handler or zero-delay timer threw in this run."
    return "These threw in this run, and a name set after the throw is never defined:\n" + "\n".join(problems)


def late_read_problems(result: dict) -> list:
    out = []
    for r in result["late_reads"]:
        if r.get("own"):  # the script declares the name itself
            out.append(f"  - {r['reader']} reads window.{r['name']} while it loads{_at(r)}, but {r['name']} is its "
                       f"own top-level const / let / class, which never becomes a window property, so the read is "
                       f"always undefined. Read it bare ({r['name']}), or set window.{r['name']} = {r['name']} "
                       f"before that read.")
            continue
        out.append(f"  - {r['reader']} reads window.{r['name']} while it loads{_at(r)}, but {r['name']} is a "
                   f"top-level const / let / class in {r['definer']}, which never becomes a window property, so "
                   f"the read is always undefined. Read it bare ({r['name']}), or have {r['definer']} also set "
                   f"window.{r['name']}.")
    return out


# ---------------------------------------------------------------------------
# The real page
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def page_scripts() -> list:
    return read_page_scripts()


@pytest.fixture(scope="module")
def load_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("load_order")


@pytest.fixture(scope="module")
def page_load(page_scripts, load_dir) -> dict:
    return run_page(page_scripts, load_dir, "page")


def test_every_script_loads_without_throwing(page_load):
    problems = load_error_problems(page_load)
    assert not problems, (
        "These scripts failed while the canary loaded the page:\n" + "\n".join(problems) + "\n"
        "A missing file: fix that <script>'s src. Any other is either a gap in the stub (the script used a "
        "browser feature STUB_JS doesn't have: add a plain stand-in for it to STUB_JS in "
        "tests/test_load_order_canary_js.py, never a stand-in for one of FCC's own names) or a real load-time "
        "error (it would throw in a browser too: fix the script). A TypeError on null from the DOM is real only "
        "when it is document.body read in a <head> script, or a lookup of an element the templates put below the "
        "script's tag (the stub's DOM holds the templates' elements by position): look it up later (on "
        "DOMContentLoaded), or move the <script> below it. A null from a query of an element only code the stub "
        "never runs would build (a fetch answer, a delayed timer), of anything under the dummy the stub answers "
        "for an id no template or script holds or a selector it can't read (it holds only what a script put in "
        "it), or of HTML the stub's plain reader builds otherwise than a browser, is a limit of the stub, and so is "
        "an undefined from indexing the empty list it answers to querySelectorAll of a selector it can't read: "
        "teach STUB_JS to build it rather than change the script for the canary. "
        "Until it loads, the early-read check can't see past the throw.")


def test_every_inline_script_parses_with_its_server_values_as_null(page_scripts, page_load):
    """The canary runs an inline script with each {{ ... }} replaced by null;
    that must leave it valid JavaScript, or nothing after the broken line is
    checked. (Today the last script's server values are in `= {{ ... }};`
    and inside a string, both fine as null.)"""
    inline = [s for s in page_scripts if s["kind"] == "inline"]
    assert any("= null;" in s["code"] for s in inline), (
        "No inline script on the page assigns a {{ ... }} server value any more, so this check guards "
        "nothing as written: point the line above at an inline script that still holds one, or drop it.")
    broken = [e for e in page_load["errors"]
              if e["phase"] == "compile" and e["script"] in {s["name"] for s in inline}]
    assert not broken, "\n".join(
        [f"  - {e['script']}: {e['message']} (at {e['at']})" for e in broken]
        + ["With each {{ ... }} as null these inline scripts don't parse. If the template's own JavaScript is "
           "fine, a value sits where null isn't valid (a name, `{{ a }}{{ b }}`): put the value in a string or "
           "a JSON value (|tojson), or teach the canary (read_page_scripts) a placeholder that parses there."])


def test_no_script_reads_at_load_a_name_a_later_script_defines(page_load):
    problems = early_read_problems(page_load, ALLOWED_EARLY_READS)
    assert not problems, (
        "These scripts read, while they load, a name a later script on the page defines, so they get "
        "undefined there (an `if (window.X)` guard silently does nothing):\n" + "\n".join(problems) + "\n"
        "Move the read into a function that runs later (on DOMContentLoaded, or in a handler such as a "
        "click; a zero-delay timer is no fix), or load the defining script earlier in "
        "templates/components/scripts.html (a line about a name the script declares itself says what fits "
        "it). If the early read "
        "is deliberate and harmless (a guard meant to find nothing at load that is tried again later), add it "
        "to ALLOWED_EARLY_READS in tests/test_load_order_canary_js.py as (reader, name): the reason.")


def test_each_allowed_early_read_is_still_read_early_and_says_why(page_load):
    found = {(r["reader"], r["name"]) for r in page_load["early_reads"]}
    stale = [key for key in ALLOWED_EARLY_READS if key not in found]
    unexplained = [key for key, why in ALLOWED_EARLY_READS.items() if not str(why or "").strip()]
    assert not stale, (
        f"ALLOWED_EARLY_READS lists {stale}, but no script reads that name early any more: remove the "
        f"entry, so a new early read of it is caught again.")
    assert not unexplained, f"ALLOWED_EARLY_READS entries {unexplained} have no reason: say why the read is safe."


def test_no_script_throws_only_when_a_zero_delay_timer_runs_late(page_load):
    problems = late_timer_problems(page_load)
    assert not problems, _msg(
        "These scripts throw while they load, or these zero-delay timers throw, when a script's zero-delay "
        "timers run only once the next script has loaded, as a browser may (a script fetched ahead runs "
        "without a wait):",
        "\n".join(problems),
        "Every name such a script reads, or such a timer sets, after the throw goes unjudged, an allowed "
        "early read's script included. Define the name while the script before it loads, outside the timer, "
        "or read it later (on DOMContentLoaded, or in a handler); and keep a namespace a timer calls into "
        "whole, never replaced by the next script.")


def test_no_script_reads_window_dot_a_top_level_const_at_load(page_load):
    problems = late_read_problems(page_load)
    assert not problems, "\n".join(["These reads are always undefined in a browser:"] + problems)


def test_every_handler_and_zero_delay_timer_runs_to_its_end(page_load):
    """A DOMContentLoaded / load handler or a zero-delay timer that throws
    against the stub isn't a load error (in a browser it would run later, on
    the page it would see), but it stops there: every name it would set after
    the throwing line never enters the definer map, so a load-time read of
    that name goes unjudged (review finding ra-3). On today's page every one
    runs to its end."""
    problems = diagnostic_problems(page_load)
    assert not problems, _msg(
        "These DOMContentLoaded / load handlers or zero-delay timers threw while the canary ran them:\n"
        + "\n".join(problems) + "\n" + _UNJUDGED)


def test_the_stub_stands_in_only_for_the_browser(page_load):
    """Pass 2 plants only the names the stub doesn't have, so a stub copy of
    one of FCC's own names (added to get a script to load, say) would hide
    every early read of that name."""
    overlaps = [o for o in page_load["stub_overlaps"] if o["name"] not in STUB_NAMES_THE_PAGE_SETS]
    assert not overlaps, "\n".join(
        [f"  - the stub puts {o['name']} on window, and {o['script']} {o['how']}." for o in overlaps]
        + ["Take an FCC name out of STUB_JS: the canary must see it go undefined until its own script defines "
           "it. A browser API that FCC replaces on purpose goes in STUB_NAMES_THE_PAGE_SETS with why."])
    unexplained = [name for name, why in STUB_NAMES_THE_PAGE_SETS.items() if not str(why or "").strip()]
    assert not unexplained, f"STUB_NAMES_THE_PAGE_SETS entries {unexplained} have no reason."


def test_every_file_under_static_js_is_on_the_page_exactly_once(page_scripts):
    """A module split that forgets to add its new file to scripts.html, or a
    script added twice (its listeners and shortcuts would register twice)."""
    loads = Counter(s["name"] for s in page_scripts if s["kind"] in ("file", "cdn"))
    where: dict = {}
    for s in page_scripts:
        where.setdefault(s["name"], []).append(s["where"])
    files = sorted(p.relative_to(STATIC).as_posix() for p in (STATIC / "js").rglob("*.js"))
    missing = [f for f in files if not loads[f]]
    twice = {name: where[name] for name, n in loads.items() if n > 1}
    assert not missing, (
        f"These files are under static/js but no <script> on the page loads them: {missing}. Add each to "
        f"templates/components/scripts.html where it belongs in the order (a module split must add its new "
        f"file), or delete it if nothing uses it.")
    assert not twice, (
        f"These scripts load more than once: {twice}. A second load runs the whole file again (its "
        f"listeners and shortcuts register twice): keep one <script> for each.")


def test_every_script_the_page_loads_is_on_disk(page_scripts):
    """Compared by exact name, so a wrong letter case is caught on Windows too
    (the container's file system is case-sensitive)."""
    on_disk = {p.relative_to(STATIC).as_posix() for p in STATIC.rglob("*") if p.is_file()}
    absent = [f"{s['where']} loads {s['name']}" for s in page_scripts
              if s["kind"] == "file" and s["name"] not in on_disk]
    assert not absent, (
        f"These scripts are not on disk under static/ (a renamed or moved module, or a wrong letter "
        f"case): {absent}.")


# The forms of an assertion message that are a string by their shape: a string
# literal, an f-string, a + of those, a string's .join(...), or a call of str,
# _msg, _pinned or _pinned_readers.
_STRING_CALLS = {"str", "_msg", "_pinned", "_pinned_readers"}


def _is_string_form(node) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _is_string_form(node.left) and _is_string_form(node.right)
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Name) and f.id in _STRING_CALLS:
            return True
        return (isinstance(f, ast.Attribute) and f.attr == "join" and isinstance(f.value, ast.Constant)
                and isinstance(f.value.value, str))
    return False


# The files held to it: this one, and Group 68.10's other tests, whose messages hold a
# run's output or what a scan found (Group 68's review, E9: test_node_missing_68_10.py
# showed its pytest run's last 4000 characters in a tuple, cut to 240).
STRING_MESSAGE_FILES = ("test_load_order_canary_js.py", "test_node_missing_68_10.py", "test_pinned_cdn_68_10.py")


def test_every_assertion_message_here_is_a_string():
    """pytest shows an assertion message that isn't a string through saferepr,
    which cuts it at 240 characters: a tuple message lost what the run found,
    and a list or a dict message most of itself (Group 68.10). Every message
    in these files is a string by its shape; build one from parts with _msg, or
    an f-string."""
    loose = []
    for name in STRING_MESSAGE_FILES:
        tree = ast.parse((Path(__file__).parent / name).read_text(encoding="utf-8"))
        loose += [f"{name}:{n.lineno}" for n in ast.walk(tree)
                  if isinstance(n, ast.Assert) and n.msg is not None and not _is_string_form(n.msg)]
    assert not loose, (
        f"These asserts' messages aren't strings by their shape ({', '.join(sorted(loose))}): pytest would "
        f"cut them at 240 characters. Build each with _msg(...), which joins its parts as text, or as an "
        f"f-string.")


# The check of the review's fixes (K4): E9's class anywhere in tests/. A message that holds a run's
# output (a subprocess's stdout or stderr, what capsys read, or a name built from them) in a tuple,
# a list, a dict or a set goes through saferepr, which cuts it to about 240 characters: the middle
# of the output, often the line that says why, is lost. A string message is shown whole. Ten such
# messages were left in Group 68.4's, 68.9's and 45.9's tests. A run's output is an attribute of
# those names, what capsys read, or what a call that reads a run answers: communicate(),
# check_output(), getoutput() and getstatusoutput() (the end check of Group 68, B3: they were
# missed), and os.popen(), read under the other names the file gives these calls (an import's
# `as`, or a plain assignment: the check of the end check's fixes, N10). It can't see a message a
# helper builds, a container kept in a name first, output reached through a name it wasn't
# assigned from (a parameter), a call handed in or wrapped (functools.partial, a lambda), or an
# assert outside a function.
_OUTPUT_ATTRS = frozenset({"stdout", "stderr", "out", "err", "output"})
_OUTPUT_CALLS = frozenset({"readouterr", "communicate", "check_output", "getoutput", "getstatusoutput",
                           "popen"})
_CONTAINER_MESSAGES = (ast.Tuple, ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp,
                       ast.GeneratorExp)


def _named(node):
    """The name a call's function, or a value, goes by: `x.check_output` and `check_output`
    both read `check_output`."""
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None


def _output_calls(tree) -> frozenset:
    """_OUTPUT_CALLS and the other names the file gives them (N10): an import's `as`
    (`from subprocess import check_output as run_it`) and a plain assignment
    (`grab = subprocess.check_output`)."""
    calls = set(_OUTPUT_CALLS)
    while True:
        before = len(calls)
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                calls |= {a.asname for a in n.names if a.asname and a.name in calls}
            elif isinstance(n, ast.Assign) and _named(n.value) in calls:
                calls |= {t.id for t in n.targets if isinstance(t, ast.Name)}
        if len(calls) == before:
            return frozenset(calls)


def _mentions_output(node, names, calls=_OUTPUT_CALLS) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Attribute) and n.attr in _OUTPUT_ATTRS:
            return True
        if isinstance(n, ast.Name) and n.id in names:
            return True
        if isinstance(n, ast.Call) and _named(n.func) in calls:
            return True
    return False


def _output_names(scope, calls=_OUTPUT_CALLS) -> set:
    """The names a function binds to a run's output, followed through names built from them."""
    names = set()
    while True:
        before = len(names)
        for n in ast.walk(scope):
            if (isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr))
                    and n.value is not None and _mentions_output(n.value, names, calls)):
                for target in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                    names |= {x.id for x in ast.walk(target) if isinstance(x, ast.Name)}
        if len(names) == before:
            return names


def run_output_in_loose_messages(tree) -> list:
    """(line, message) of each assert whose message holds a run's output in a container."""
    found = {}
    calls = _output_calls(tree)
    for scope in ast.walk(tree):
        if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        names = _output_names(scope, calls)
        for n in ast.walk(scope):
            if (isinstance(n, ast.Assert) and isinstance(n.msg, _CONTAINER_MESSAGES)
                    and _mentions_output(n.msg, names, calls)):
                found[n.lineno] = ast.unparse(n.msg)
    return sorted(found.items())


def test_no_assertion_message_in_tests_holds_a_runs_output_in_a_tuple():
    """Every test file, this folder's helpers included (the check of the review's fixes, K4)."""
    loose = []
    for path in sorted(Path(__file__).parent.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        loose += [f"{path.name}:{line}: {text[:90]}" for line, text in run_output_in_loose_messages(tree)]
    assert not loose, _msg(
        f"These asserts hold a run's output in a tuple, a list, a dict or a set, which pytest cuts to about "
        f"240 characters, losing the middle of the output: make each an f-string "
        f"(f\"exit status {{proc.returncode}}:\\n{{out[-3000:]}}\"), or build it with _msg(...).", loose)


def test_the_run_output_rule_sees_each_shape():
    """The rule above, on one made-up test: a slice of stdout, a name built from the output and
    then sliced, and capsys's text in a dict are each caught; a tuple of other values, an
    f-string and a plain name aren't."""
    src = (
        "\n"
        "def t(capsys, proc):\n"
        "    out = proc.stdout + proc.stderr\n"
        "    tail = out[-3000:]\n"
        "    assert a, (proc.returncode, proc.stdout[-3000:])\n"
        "    assert b, [tail]\n"
        "    assert c, {'out': capsys.readouterr().out}\n"
        "    assert d, (x, y)\n"
        "    assert e, f'{proc.returncode}: {out[-3000:]}'\n"
        "    assert f, out\n")
    assert [line for line, _ in run_output_in_loose_messages(ast.parse(src))] == [5, 6, 7], _msg(
        run_output_in_loose_messages(ast.parse(src)))


def test_the_run_output_rule_sees_the_stdlibs_other_ways_to_read_a_run():
    """The end check of Group 68 (B3): output taken by communicate(), check_output() or
    getoutput() was no run's output to the rule, so such a message held in a tuple passed.
    RED on e4e4d5c9: none of the three was caught."""
    src = (
        "\n"
        "def t(p, subprocess):\n"
        "    out, err = p.communicate(timeout=60)\n"
        "    log = subprocess.check_output(['x'], text=True)\n"
        "    status, said = subprocess.getstatusoutput('x')\n"
        "    assert a, (p.returncode, out[-3000:], err[-3000:])\n"
        "    assert b, [len(log), log[-3000:]]\n"
        "    assert c, (status, said)\n"
        "    assert d, (p.returncode, 'fine')\n")
    assert [line for line, _ in run_output_in_loose_messages(ast.parse(src))] == [6, 7, 8], _msg(
        run_output_in_loose_messages(ast.parse(src)))


def test_the_run_output_rule_sees_popen_and_the_other_names_a_file_gives_a_call():
    """The check of the end check's fixes (N10): os.popen(...).read() was no run's output to
    the rule, and neither was a call the file named otherwise (`from subprocess import
    check_output as run_it`, `grab = subprocess.check_output`), so such a message held in a
    tuple passed. RED on e6860277: none of the three was caught."""
    src = (
        "\n"
        "from subprocess import check_output as run_it\n"
        "import subprocess\n"
        "def t(cmd):\n"
        "    piped = os.popen(cmd).read()\n"
        "    aliased = run_it(['x'], text=True)\n"
        "    grab = subprocess.check_output\n"
        "    kept = grab(['y'])\n"
        "    assert a, (1, piped[-3000:])\n"
        "    assert b, (1, aliased[-3000:])\n"
        "    assert c, [kept]\n"
        "    assert d, (1, 'fine', grab)\n")
    assert [line for line, _ in run_output_in_loose_messages(ast.parse(src))] == [9, 10, 11], _msg(
        run_output_in_loose_messages(ast.parse(src)))


def test_the_instrument_sees_each_kind_of_definition(page_scripts, page_load):
    """The definer map, which every early read is judged against."""
    d = page_load["definers"]
    lexical = set(page_load["lexical"])
    # const + window.showToast = ...
    assert d.get("showToast") == "js/modules/inv_core.js", _msg(
        _pinned("showToast", "js/modules/inv_core.js"), d.get("showToast"))
    # window.X = ... in an IIFE
    assert d.get("openSlotPicker") == "js/modules/slot_picker.js", _msg(
        _pinned("openSlotPicker", "js/modules/slot_picker.js"), d.get("openSlotPicker"))
    # registerShortcut is first defined by the queueing shim near the top of
    # scripts.html, not by shortcuts_registry.js, which replaces it later.
    shim = [s["name"] for s in page_scripts
            if s["kind"] == "inline" and "window.__pendingShortcuts = []" in s["code"]]
    assert len(shim) == 1 and shim[0].startswith(SCRIPTS_HTML + ":"), _msg(
        f"This proof looks for the shortcut queueing shim (`window.__pendingShortcuts = []`) in one inline "
        f"script of {SCRIPTS_HTML}: if it moved or changed, point the proof at it.", shim)
    assert d.get("registerShortcut") == shim[0], _msg(
        _pinned("registerShortcut", f"the queueing shim, {shim[0]}"), d.get("registerShortcut"))
    # A top-level let (never on window), and an indented const in an inline
    # script, which a column-0 search for declarations would miss.
    assert d.get("state") == "js/modules/inv_core.js" and "state" in lexical, _msg(
        _pinned("state", "js/modules/inv_core.js, as a top-level let"), d.get("state"))
    tail = [s["name"] for s in page_scripts if s["kind"] == "inline" and "const SPOOLMAN_URL" in s["code"]]
    assert len(tail) == 1 and tail[0].startswith("templates/dashboard.html:"), _msg(
        _pinned("SPOOLMAN_URL", "an inline script of templates/dashboard.html, as a const"), tail)
    assert d.get("SPOOLMAN_URL") == tail[0] and "SPOOLMAN_URL" in lexical, _msg(
        _pinned("SPOOLMAN_URL", f"{tail[0]}, as a const"), d.get("SPOOLMAN_URL"))
    # A name a DOMContentLoaded handler defines (scripts.html's last script
    # sets these two in its handler) is defined after every script.
    # (A string message: pytest cuts a tuple's repr short, and this one must
    # show what threw.)
    for name in ("personMayPress", "sendInScanOrder"):
        assert d.get(name) == HANDLERS, (
            f"{_thrown(page_load)}\n{_pinned(name, 'a DOMContentLoaded handler')} In this run its definer is "
            f"{d.get(name)!r}.")
        assert page_load["handler_definers"][name].startswith(
            f"the DOMContentLoaded handler added at {SCRIPTS_HTML}:"), (
            f"{_thrown(page_load)}\n{_pinned(name, f'the DOMContentLoaded handler in {SCRIPTS_HTML}')} In this "
            f"run it is set by {page_load['handler_definers'][name]!r}.")
    # Each CDN library defines what the real bundle defines.
    for part, names in CDN_GLOBALS.items():
        cdn = [s["name"] for s in page_scripts if s["kind"] == "cdn" and part in s["name"]]
        assert len(cdn) == 1, _msg(
            f"CDN_GLOBALS lists {part!r}, which names {len(cdn)} of the page's CDN scripts: if the page no longer "
            f"loads that library, take it out of CDN_GLOBALS (and its stand-ins out of STUB_JS).", cdn)
        assert {n: d.get(n) for n in names} == {n: cdn[0] for n in names}, _msg(
            f"{cdn[0]} should define {list(names)} (CDN_GLOBALS): a stand-in in STUB_JS is missing, or a page "
            f"script defines one of them first.", {n: d.get(n) for n in names})
    # And reads are seen at all: the modules that check a flag of their own
    # before setting it.
    assert page_load["self_reads"] > 0 and page_load["reads_recorded"] >= page_load["self_reads"]


# ---------------------------------------------------------------------------
# Mutation proofs: the real page plus one change
# ---------------------------------------------------------------------------

def _early(result: dict) -> set:
    return {(r["reader"], r["name"], r["definer"]) for r in result["early_reads"]}


def test_a_window_read_before_its_definer_is_reported(page_scripts, load_dir):
    fake = "FAKE script before inv_core.js reading window.openSlotPicker"
    result = run_page(with_fake(page_scripts, "if (window.openSlotPicker) {}", fake,
                                before="js/modules/inv_core.js"), load_dir, "fake-window-read")
    assert _early(result) == {(fake, "openSlotPicker", "js/modules/slot_picker.js")}, _msg(
        _pinned("openSlotPicker", "js/modules/slot_picker.js"), result["early_reads"])
    assert result["early_reads"][0]["at"].startswith(fake + ":1:"), _msg(result["early_reads"])
    problems = early_read_problems(result, ALLOWED_EARLY_READS)
    assert len(problems) == 1 and fake in problems[0] and "js/modules/slot_picker.js" in problems[0], _msg(problems)
    assert result["errors"] == [], _msg(result["errors"])


def test_a_bare_typeof_before_its_definer_is_reported(page_scripts, load_dir):
    fake = "FAKE script before inv_core.js testing typeof processScan"
    result = run_page(with_fake(page_scripts, "if (typeof processScan === 'function') {}", fake,
                                before="js/modules/inv_core.js"), load_dir, "fake-typeof")
    assert _early(result) == {(fake, "processScan", "js/modules/inv_cmd.js")}, _msg(
        _pinned("processScan", "js/modules/inv_cmd.js"), result["early_reads"])
    assert result["errors"] == [], _msg(result["errors"])


def test_the_same_read_after_its_definer_is_not_reported(page_scripts, load_dir):
    """The read of window.mountOverlay is fine right after overlay_mount.js and
    reported right before it: what the canary judges is the order."""
    fake = "FAKE script reading window.mountOverlay"
    after = run_page(with_fake(page_scripts, "if (window.mountOverlay) {}", fake,
                               after="js/modules/overlay_mount.js"), load_dir, "fake-after")
    assert after["early_reads"] == [] and after["errors"] == [], _msg(after)
    before = run_page(with_fake(page_scripts, "if (window.mountOverlay) {}", fake,
                                before="js/modules/overlay_mount.js"), load_dir, "fake-before")
    assert _early(before) == {(fake, "mountOverlay", "js/modules/overlay_mount.js")}, _msg(
        _pinned("mountOverlay", "js/modules/overlay_mount.js"), before["early_reads"])


def test_moving_inv_core_late_is_reported(page_scripts, load_dir):
    """The real reorder: inv_core.js loaded just before titlebar_prefs.js."""
    result = run_page(with_moved(page_scripts, "js/modules/inv_core.js", before="js/modules/titlebar_prefs.js"),
                      load_dir, "inv-core-late")
    early = _early(result)
    readers = _pinned_readers("installFieldScanCapture and state (both inv_core.js's)",
                              ["js/modules/inv_stock.js", "js/modules/inv_loc_mgr.js"])
    assert ("js/modules/inv_stock.js", "installFieldScanCapture", "js/modules/inv_core.js") in early, _msg(readers, early)
    assert ("js/modules/inv_loc_mgr.js", "state", "js/modules/inv_core.js") in early, _msg(readers, early)
    at = {(r["reader"], r["name"]): r["at"] for r in result["early_reads"]}
    assert "(js/modules/inv_stock.js:" in at["js/modules/inv_stock.js", "installFieldScanCapture"], _msg(at)
    assert at["js/modules/inv_loc_mgr.js", "state"].startswith("js/modules/inv_loc_mgr.js:"), _msg(at)
    errors = [e for e in result["errors"] if e["script"] == "js/modules/inv_loc_mgr.js"]
    assert errors and errors[0]["message"] == "ReferenceError: state is not defined", _msg(readers, result["errors"])
    problems = early_read_problems(result, ALLOWED_EARLY_READS)
    assert any(p.startswith("  - js/modules/inv_stock.js reads installFieldScanCapture") for p in problems), _msg(problems)
    assert any(p.startswith("  - js/modules/inv_loc_mgr.js (an error while it loads)")
               for p in load_error_problems(result))


def test_without_the_shortcut_shim_the_2026_08_drop_is_reported(page_scripts, load_dir):
    """The real precedent: without the queueing shim at the top of
    scripts.html, the modules that register their shortcuts at load read
    registerShortcut before shortcuts_registry.js defines it, and those
    shortcuts were silently missing from the ? overlay (fixed 2026-08-05)."""
    shim = [s for s in page_scripts if s["kind"] == "inline" and "window.__pendingShortcuts = []" in s["code"]]
    assert len(shim) == 1, _msg(shim)
    result = run_page([s for s in page_scripts if s is not shim[0]], load_dir, "no-shim")
    readers = {r["reader"] for r in result["early_reads"] if r["name"] == "registerShortcut"}
    assert {"js/modules/inv_cmd.js", "js/modules/inv_wizard.js"} <= readers, _msg(
        _pinned_readers("registerShortcut", ["js/modules/inv_cmd.js", "js/modules/inv_wizard.js"]),
        result["early_reads"])
    assert {(r["name"], r["definer"]) for r in result["early_reads"]} == {
        ("registerShortcut", "js/modules/shortcuts_registry.js")}, _msg(
        _pinned("registerShortcut (without the shim)", "js/modules/shortcuts_registry.js"), result["early_reads"])


def test_a_window_read_of_a_top_level_const_is_reported(page_scripts, load_dir):
    """`state` is a top-level let in inv_core.js: window.state is undefined
    however late it is read."""
    fake = "FAKE script after inv_core.js reading window.state"
    result = run_page(with_fake(page_scripts, "if (window.state) {}", fake, after="js/modules/inv_core.js"),
                      load_dir, "fake-window-lexical")
    assert [(r["reader"], r["name"], r["definer"]) for r in result["late_reads"]] == [
        (fake, "state", "js/modules/inv_core.js")], _msg(
        _pinned("state", "js/modules/inv_core.js, as a top-level let"), result["late_reads"])
    assert result["early_reads"] == [], _msg(result["early_reads"])


def test_a_scripts_window_read_of_its_own_top_level_const_is_reported(page_scripts, load_dir):
    """A script's own window.X read of a top-level const / let / class it
    declares itself, when no later script sets window.X, is always undefined:
    the name never becomes a window property (review finding ra-2: it was
    counted as the script reading its own name, and never reported). The
    finding's own shape, a copy of inv_core.js reading window.state at its
    end, and fakes with names of their own: a let, a class, and a const read
    in a zero-delay timer the script queues."""
    module = "js/modules/inv_core.js"
    src = (STATIC / module).read_text(encoding="utf-8")
    assert re.search(r"^let state\b", src, re.M), _msg(
        _pinned("state", f"{module}, as a top-level let"), "no top-level `let state` in it")
    copy = load_dir / "own_inv_core.js"
    copy.write_text(src + "\nif (window.state && window.state.heldSpools) { window.__fakeRestore = 1; }\n",
                    encoding="utf-8")
    page = [dict(s, file=str(copy)) if s["name"] == module else s for s in page_scripts]
    fakes = {
        "FAKE own let read off window": ("let fakeOwnLet = 1;\nif (window.fakeOwnLet) {}", "fakeOwnLet"),
        "FAKE own class read off window": ("class FakeOwnClass {}\nif (window.FakeOwnClass) {}", "FakeOwnClass"),
        "FAKE own const read off window in a zero-delay timer": (
            "const fakeOwnTimed = 1;\nsetTimeout(() => { if (window.fakeOwnTimed) {} }, 0);", "fakeOwnTimed"),
    }
    for fake, (code, _) in fakes.items():
        page = with_fake(page, code, fake, after="js/modules/titlebar_prefs.js")
    result = run_page(page, load_dir, "fake-own-lexical")
    expected = {(module, "state", module)} | {(fake, name, fake) for fake, (_, name) in fakes.items()}
    assert {(r["reader"], r["name"], r["definer"]) for r in result["late_reads"]} == expected, _msg(
        _pinned("state", f"{module}, as a top-level let"), result["late_reads"])
    assert result["early_reads"] == [] and result["errors"] == [], _msg(result)
    at = {r["name"]: r["at"] for r in result["late_reads"]}
    assert at["state"].startswith(module + ":"), _msg(at)
    assert at["fakeOwnLet"].startswith("FAKE own let read off window:2:"), _msg(at)
    problems = late_read_problems(result)
    assert len(problems) == 4, _msg(problems)
    for p in problems:
        assert "its own top-level const / let / class" in p and "always undefined" in p, _msg(p)
    words = [p for p in problems if " reads window.state " in p]
    assert len(words) == 1 and "Read it bare (state)" in words[0], _msg(problems)


def test_a_window_read_before_a_later_script_puts_the_const_on_window_is_early(page_scripts, load_dir):
    """When a later script does set window.state, a window.state read before it
    is an early read against that script, not one that is always undefined."""
    reader = "FAKE script after inv_core.js reading window.state"
    setter = "FAKE script after it setting window.state = state"
    page = with_fake(page_scripts, "if (window.state) {}", reader, after="js/modules/inv_core.js")
    page = with_fake(page, "window.state = state;", setter, after=reader)
    result = run_page(page, load_dir, "fake-window-lexical-set-later")
    assert _early(result) == {(reader, "state", setter)}, _msg(
        _pinned("state", "js/modules/inv_core.js, as a top-level let"), result["early_reads"])
    assert result["late_reads"] == [] and result["errors"] == [], _msg(result)


def test_a_script_scope_alias_of_a_later_scripts_name_is_reported(page_scripts, load_dir):
    """`const { openSlotPicker } = window;` at the top of a script that loads
    before slot_picker.js leaves the alias undefined for good: the script
    declares the name itself, and read window.openSlotPicker before
    slot_picker.js put it there. Its own read is early against slot_picker.js,
    not a self-read (review finding r2-2)."""
    fake = "FAKE script before slot_picker.js aliasing openSlotPicker at script scope"
    result = run_page(with_fake(page_scripts, "const { openSlotPicker } = window;", fake,
                                before="js/modules/slot_picker.js"), load_dir, "fake-alias")
    assert _early(result) == {(fake, "openSlotPicker", "js/modules/slot_picker.js")}, _msg(
        _pinned("openSlotPicker", "js/modules/slot_picker.js"), result["early_reads"])
    assert result["early_reads"][0]["at"].startswith(fake + ":1:"), _msg(result["early_reads"])
    problems = early_read_problems(result, ALLOWED_EARLY_READS)
    assert len(problems) == 1 and "declares openSlotPicker itself" in problems[0], _msg(problems)
    assert "taken from window.openSlotPicker" in problems[0], _msg(problems)
    assert result["errors"] == [] and result["late_reads"] == [], _msg(result)


def test_an_own_read_of_a_name_a_later_script_puts_on_window_says_what_it_is(page_scripts, load_dir):
    """A script that declares X itself and reads window.X before a later
    script sets it reads too early either way, but what is true differs
    (review finding ra-6). Read while X's own declaration runs (destructuring,
    an initializer, an IIFE in one), it takes an alias of window.X that is
    undefined when it is taken; a later assignment may refresh it. Read
    anywhere else (the script's own value read back off window, a function it
    declares, called later), the bare X usually holds the script's own value,
    though an alias a later top-level assignment took (`X = window.X;`) reads
    the same way, so the words offer both remedies.
    Neither is fixed by loading the setter earlier: a setter that reads the
    script's binding (`window.X = X;`) would then throw."""
    setter = "FAKE setter after the readers"
    readers = {  # fake -> (code, name, read while its declaration runs)
        "FAKE own value read off window": (
            "let fakeShared = { ready: true };\nif (window.fakeShared && window.fakeShared.ready) {}",
            "fakeShared", False),
        "FAKE alias refreshed on DOMContentLoaded": (
            "let fakeAlias = window.fakeAlias;\n"
            "document.addEventListener('DOMContentLoaded', () => { fakeAlias = window.fakeAlias; });",
            "fakeAlias", True),
        "FAKE destructured alias": ("const { fakeDestructured } = window;", "fakeDestructured", True),
        "FAKE alias from an IIFE": ("const fakeIife = (() => window.fakeIife)();", "fakeIife", True),
        "FAKE function called later": ("const fakeLater = () => window.fakeLater;\nfakeLater();", "fakeLater", False),
    }
    page, last = page_scripts, "js/modules/titlebar_prefs.js"
    for fake, (code, _, _) in readers.items():
        page, last = with_fake(page, code, fake, after=last), fake
    page = with_fake(page, "window.fakeShared = fakeShared;\nwindow.fakeAlias = 1;\nwindow.fakeDestructured = 1;\n"
                           "window.fakeIife = 1;\nwindow.fakeLater = 1;", setter, after=last)
    result = run_page(page, load_dir, "fake-own-reads")
    assert _early(result) == {(fake, name, setter) for fake, (_, name, _) in readers.items()}, _msg(result["early_reads"])
    assert result["errors"] == [] and result["late_reads"] == [], _msg(result)
    problems = {r["reader"]: p for r, p in zip(result["early_reads"], early_read_problems(result, {}))}
    for fake, (_, name, taken) in readers.items():
        p = problems[fake]
        assert f"reads window.{name} while it loads" in p and f"declares {name} itself" in p, _msg(p)
        assert "for good" not in p and "earlier" not in p, _msg(p)
        if taken:
            assert f"taken from window.{name}" in p and f"Read window.{name} where it is used" in p, _msg(p)
        else:
            assert "taken from" not in p, _msg(p)
            assert (f"so that read is undefined: read window.{name} only once {setter} has run, or, where "
                    f"{name} holds the script's own value (not a copy of window.{name}), read the bare "
                    f"{name}." in p), _msg(p)


def test_an_alias_in_a_real_module_is_reported(page_scripts, load_dir):
    """The finding's own shape, on a copy of inv_cmd.js (which loads before
    slot_picker.js): a script-scope `const { openSlotPicker } = window;` with
    its uses made bare. In a browser a Dryer Box or Printer-row scan would skip
    the slot picker for good, and its open would throw."""
    module, provider = "js/modules/inv_cmd.js", "js/modules/slot_picker.js"
    src = (STATIC / module).read_text(encoding="utf-8")
    assert "window.openSlotPicker" in src and _index(page_scripts, module) < _index(page_scripts, provider), (
        f"{module} no longer reads window.openSlotPicker, or no longer loads before {provider}: point this proof "
        f"at a module that reads a later script's window name.")
    copy = load_dir / "alias_inv_cmd.js"
    copy.write_text("const { openSlotPicker } = window;\n" + src.replace("window.openSlotPicker", "openSlotPicker"),
                    encoding="utf-8")
    page = [dict(s, file=str(copy)) if s["name"] == module else s for s in page_scripts]
    result = run_page(page, load_dir, "alias-inv-cmd")
    assert _early(result) == {(module, "openSlotPicker", provider)}, _msg(result["early_reads"])
    assert result["early_reads"][0]["at"].startswith(module + ":1:"), _msg(result["early_reads"])


def test_a_provider_moved_into_a_dom_ready_handler_is_reported(page_scripts, load_dir):
    """A copy of empty_weight_field.js that sets window.bindEmptyWeightField in
    a DOMContentLoaded handler instead of at load: inv_wizard.js, which binds
    the wizard's empty-weight field once while it loads, would then find
    nothing and bind nothing, silently (review findings r2-1 / r5-1). The
    handlers run once every script has loaded, so a name only a handler
    defines is defined after every script."""
    module, reader = "js/modules/empty_weight_field.js", "js/modules/inv_wizard.js"
    line = "    window.bindEmptyWeightField = bindEmptyWeightField;\n"
    src = (STATIC / module).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert src.count(line) == 1 and _index(page_scripts, module) < _index(page_scripts, reader), (
        f"{module} no longer sets window.bindEmptyWeightField at load in one line, or {reader} no longer loads "
        f"after it: point this proof at another provider whose name a later script reads while it loads.")
    copy = load_dir / "dcl_empty_weight_field.js"
    copy.write_text(src.replace(line, "    document.addEventListener('DOMContentLoaded', () => {\n"
                                      "        window.bindEmptyWeightField = bindEmptyWeightField;\n"
                                      "    });\n"), encoding="utf-8")
    page = [dict(s, file=str(copy)) if s["name"] == module else s for s in page_scripts]
    result = run_page(page, load_dir, "dcl-provider")
    assert _early(result) == {(reader, "bindEmptyWeightField", HANDLERS)}, _msg(result["early_reads"])
    read = result["early_reads"][0]
    assert f"{reader}:81:" in read["at"], _msg(
        "inv_wizard.js reads window.bindEmptyWeightField on its line 81 today: if that line moved, update the "
        "line number here.", read)
    problems = early_read_problems(result, ALLOWED_EARLY_READS)
    assert len(problems) == 1 and HANDLERS in problems[0], _msg(problems)
    assert f"the DOMContentLoaded handler added at {module}:" in problems[0], _msg(problems)
    assert result["errors"] == [], _msg(result["errors"])


def test_a_provider_moved_into_a_timer_a_handler_queues_is_reported(page_scripts, load_dir):
    """A copy of empty_weight_field.js that sets window.bindEmptyWeightField
    in a zero-delay timer queued by a DOMContentLoaded handler (the "after
    the other ready handlers" idiom), or by a load handler. In a browser that
    timer runs after every script, so inv_wizard.js's load-time read finds
    nothing and the wizard's empty-weight field is never bound (review
    finding ra-4: the handlers' timers never ran, so the name was never
    defined and the read went unjudged)."""
    module, reader = "js/modules/empty_weight_field.js", "js/modules/inv_wizard.js"
    line = "    window.bindEmptyWeightField = bindEmptyWeightField;\n"
    src = (STATIC / module).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert src.count(line) == 1 and _index(page_scripts, module) < _index(page_scripts, reader), (
        f"{module} no longer sets window.bindEmptyWeightField at load in one line, or {reader} no longer loads "
        f"after it: point this proof at another provider whose name a later script reads while it loads.")
    wrapped = {
        "DOMContentLoaded": ("    document.addEventListener('DOMContentLoaded', () => {\n"
                             "        setTimeout(() => { window.bindEmptyWeightField = bindEmptyWeightField; }, 0);\n"
                             "    });\n"),
        "load": ("    window.addEventListener('load', () => {\n"
                 "        setTimeout(() => { window.bindEmptyWeightField = bindEmptyWeightField; });\n"
                 "    });\n"),
    }
    for event, code in wrapped.items():
        copy = load_dir / f"timer_{event}_empty_weight_field.js"
        copy.write_text(src.replace(line, code), encoding="utf-8")
        page = [dict(s, file=str(copy)) if s["name"] == module else s for s in page_scripts]
        result = run_page(page, load_dir, f"timer-provider-{event}")
        assert _early(result) == {(reader, "bindEmptyWeightField", HANDLERS)}, (
            f"{event}: {_thrown(result)}\n{result['early_reads']}")
        read = result["early_reads"][0]
        assert f"{reader}:81:" in read["at"], _msg(
            "inv_wizard.js reads window.bindEmptyWeightField on its line 81 today: if that line moved, update the "
            "line number here.", read)
        problems = early_read_problems(result, ALLOWED_EARLY_READS)
        assert len(problems) == 1 and HANDLERS in problems[0], _msg(problems)
        assert f"a zero-delay timer queued by the {event} handler added at {module}:" in problems[0], _msg(problems)
        assert result["errors"] == [] and result["diagnostics"] == [], _msg(result)


def test_the_timers_handlers_queue_run_once_every_handler_of_the_event_has(page_scripts, load_dir):
    """As in a browser, one task runs every DOMContentLoaded listener, then the
    zero-delay timers they queued run, then the load listeners and theirs.
    Fakes with names of their own: a DOMContentLoaded handler's timer that
    calls a function a later DOMContentLoaded handler defines runs fine (run
    right after its own handler it would throw against the stub, a throw
    that would fail the page); a load handler sees what such a timer defined;
    a timer such a timer queues runs too, under the handler that started it;
    one with a delay, or cleared, never does; and a throw in a timer a
    handler queued is a diagnostic naming that handler."""
    first = "FAKE A: a DOMContentLoaded handler whose timers use what a later handler defines"
    second = "FAKE B: a later DOMContentLoaded handler defining fakeLaterFn"
    third = "FAKE C: a load handler using what a DOMContentLoaded handler's timer defined"
    page = with_fake(page_scripts, "document.addEventListener('DOMContentLoaded', () => {\n"
                                   "  setTimeout(() => {\n"
                                   "    window.fakeLaterFn();\n"
                                   "    window.fakeFromTimer = 1;\n"
                                   "    setTimeout(() => { window.fakeNestedFromTimer = 1; }, 0);\n"
                                   "  }, 0);\n"
                                   "  setTimeout(() => { window.fakeDelayedFromHandler = 1; }, 50);\n"
                                   "  clearTimeout(setTimeout(() => { window.fakeClearedFromHandler = 1; }, 0));\n"
                                   "});", first, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "document.addEventListener('DOMContentLoaded', () => { window.fakeLaterFn = function () {}; });",
                     second, after=first)
    page = with_fake(page, "window.addEventListener('load', () => {\n"
                           "  window.fakeLoadSaw = window.fakeFromTimer.toFixed();\n"
                           "  setTimeout(() => { null.boom; }, 0);\n"
                           "});", third, after=second)
    result = run_page(page, load_dir, "fake-handler-timers")
    assert result["errors"] == [], _msg(result["errors"])
    by = result["handler_definers"]
    queued = f"a zero-delay timer queued by the DOMContentLoaded handler added at {first}:1:"
    assert by.get("fakeLaterFn", "").startswith(f"the DOMContentLoaded handler added at {second}:1:"), _msg(by)
    assert by.get("fakeFromTimer", "").startswith(queued), _msg(by)
    assert by.get("fakeNestedFromTimer", "").startswith(queued), _msg(by)
    assert by.get("fakeLoadSaw", "").startswith(f"the load handler added at {third}:1:"), _msg(by)
    for name in ("fakeLaterFn", "fakeFromTimer", "fakeNestedFromTimer", "fakeLoadSaw"):
        assert result["definers"].get(name) == HANDLERS, _msg(name, result["definers"].get(name))
    assert "fakeDelayedFromHandler" not in result["definers"] and "fakeClearedFromHandler" not in result["definers"]
    problems = diagnostic_problems(result)
    assert len(problems) == 1 and problems[0].startswith(
        f"  - a zero-delay timer queued by the load handler added at {third}:1:"), _msg(problems)
    assert "TypeError" in problems[0], _msg(problems)


def test_a_name_only_a_handler_defines_is_defined_after_every_script(page_scripts, load_dir):
    """Fakes, each with a name of its own: a load-time read of personMayPress
    (scripts.html's last script defines it in its DOMContentLoaded handler) is
    early; a read inside a DOMContentLoaded handler is call time and stays
    quiet; a handler that throws is a diagnostic, not a load error, and the
    name it defined before it threw still counts; a window load listener is
    a handler too."""
    may_press = "FAKE before inv_core.js reading window.personMayPress at load"
    in_handler = "FAKE before inv_core.js reading window.openSlotPicker in a DOMContentLoaded handler"
    thrower = "FAKE after titlebar_prefs.js: a DOMContentLoaded handler that defines fakeReady, then throws"
    on_load = "FAKE after titlebar_prefs.js: a window load listener that defines fakeLoaded"
    reader = "FAKE before inv_core.js reading fakeReady and fakeLoaded at load"
    timed = "FAKE before inv_core.js reading personMayPress in a zero-delay timer"
    page = with_fake(page_scripts, "if (window.personMayPress) {}", may_press, before="js/modules/inv_core.js")
    page = with_fake(page, "setTimeout(() => { if (window.personMayPress) {} }, 0);", timed,
                     before="js/modules/inv_core.js")
    page = with_fake(page, "document.addEventListener('DOMContentLoaded', () => { if (window.openSlotPicker) {} });",
                     in_handler, before="js/modules/inv_core.js")
    page = with_fake(page, "if (window.fakeReady || window.fakeLoaded) {}", reader, before="js/modules/inv_core.js")
    page = with_fake(page, "document.addEventListener('DOMContentLoaded', () => {\n"
                           "  window.fakeReady = function () {};\n"
                           "  null.boom;\n"
                           "});", thrower, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "window.addEventListener('load', function () { window.fakeLoaded = 1; });", on_load,
                     after=thrower)
    result = run_page(page, load_dir, "fake-handlers")
    assert _early(result) == {(may_press, "personMayPress", HANDLERS), (reader, "fakeReady", HANDLERS),
                              (reader, "fakeLoaded", HANDLERS), (timed, "personMayPress", HANDLERS)}, (
        f"{_thrown(result)}\n{result['early_reads']}")
    # A read in a timer of a name a handler defines gets both notes, whole.
    words = [p for p in early_read_problems(result, {}) if p.startswith(f"  - {timed} ")]
    assert len(words) == 1 and "sets it, and those handlers run once every script has loaded" in words[0], _msg(words)
    assert words[0].endswith("so a timer is no fix.)") and ".:" not in words[0], _msg(words)
    assert result["errors"] == [], _msg(result["errors"])
    thrown = [d for d in result["diagnostics"] if d["phase"] == "handler" and thrower in d["script"]]
    assert len(thrown) == 1 and "TypeError" in thrown[0]["message"], _msg(result["diagnostics"])
    assert result["handler_definers"]["fakeLoaded"].startswith(f"the load handler added at {on_load}:1:"), (
        _msg(result["handler_definers"]))


def test_a_handler_that_throws_against_the_stub_is_reported(page_scripts, load_dir):
    """scripts.html's last script defines personMayPress and sendInScanOrder
    in its DOMContentLoaded handler. An edit that calls, near the top of that
    handler, a browser API the stub lacks (window.visualViewport, which every
    browser FCC targets has) stops the handler there against the stub, and
    both names drop out of the definer map, so a load-time read of either
    would go unjudged (review finding ra-3). The real-page test reports it
    and says what to do, and the instrument test's handler proof shows what
    threw instead of blaming a module split."""
    opener = "document.addEventListener('DOMContentLoaded', () => {"
    target = [s for s in page_scripts if s["kind"] == "inline" and "window.personMayPress = personMayPress" in s["code"]]
    assert len(target) == 1 and target[0]["code"].count(opener) == 1, _msg(
        _pinned("personMayPress", f"the DOMContentLoaded handler in {SCRIPTS_HTML}"), [s["name"] for s in target])
    # On the opener's own line, so every line keeps its number.
    edited = dict(target[0], code=target[0]["code"].replace(
        opener, opener + " window.visualViewport.addEventListener('resize', () => {});", 1))
    page = [edited if s is target[0] else s for s in page_scripts]
    result = run_page(page, load_dir, "handler-throws")
    assert result["errors"] == [], _msg(result["errors"])
    assert "personMayPress" not in result["definers"] and "sendInScanOrder" not in result["definers"], _msg(
        "the handler threw before it set them, so neither may be defined", result["handler_definers"])
    problems = diagnostic_problems(result)
    assert len(problems) == 1 and f"the DOMContentLoaded handler added at {SCRIPTS_HTML}:" in problems[0], _msg(problems)
    assert "TypeError" in problems[0], _msg(problems)
    thrown = problems[0].splitlines()[0].strip()  # pytest indents a message's later lines
    with pytest.raises(AssertionError) as red:
        test_every_handler_and_zero_delay_timer_runs_to_its_end(result)
    assert thrown in str(red.value), str(red.value)
    assert "add a plain stand-in for it" in str(red.value) and "goes unjudged" in str(red.value), str(red.value)
    with pytest.raises(AssertionError) as red:
        test_the_instrument_sees_each_kind_of_definition(page, result)
    assert thrown in str(red.value), str(red.value)


def test_a_zero_delay_timer_queued_at_load_reads_at_load(page_scripts, load_dir):
    """`setTimeout(() => { if (window.X) {} }, 0)` is no fix for an early read:
    while the parser waits on the network for a later script (FCC sends every
    response no-store), the browser runs the timer, and X may not be there yet
    (review findings r2-7 / r5-6). Its read is charged to the script that
    queued it. And the timer model, on a fake with names of its own: a
    zero-delay timer or interval runs right after its script (an interval
    once), a timer one queues runs too, a cleared one never does, nor one with
    a delay; a throw in one is a diagnostic, not a load error."""
    reader = "FAKE before inv_core.js reading window.openSlotPicker in a zero-delay timer"
    model = "FAKE after titlebar_prefs.js queueing timers"
    page = with_fake(page_scripts, "setTimeout(() => { if (window.openSlotPicker) {} }, 0);", reader,
                     before="js/modules/inv_core.js")
    page = with_fake(page, "(function () {\n"
                           "  setTimeout(function () { null.boom; });\n"
                           "  clearTimeout(setTimeout(() => { window.fakeCleared = 1; }, 0));\n"
                           "  setInterval(() => { window.fakeInterval = 1; }, 0);\n"
                           "  setTimeout(() => { setTimeout(() => { window.fakeNested = 1; }); }, -5);\n"
                           "  setTimeout(() => { window.fakeDelayed = 1; }, 10);\n"
                           "})();", model, after="js/modules/titlebar_prefs.js")
    result = run_page(page, load_dir, "fake-timers")
    assert _early(result) == {(reader, "openSlotPicker", "js/modules/slot_picker.js")}, _msg(
        _pinned("openSlotPicker", "js/modules/slot_picker.js"), result["early_reads"])
    assert result["early_reads"][0]["at"].startswith(reader + ":1:"), _msg(result["early_reads"])
    problems = early_read_problems(result, ALLOWED_EARLY_READS)
    assert len(problems) == 1 and "a timer is no fix" in problems[0], _msg(problems)
    assert result["errors"] == [], _msg(result["errors"])
    defined = result["definers"]
    assert defined.get("fakeInterval") == model and defined.get("fakeNested") == model, _msg(defined)
    assert "fakeCleared" not in defined and "fakeDelayed" not in defined, _msg(defined)
    thrown = [d for d in result["diagnostics"] if d["phase"] == "timer"]
    assert len(thrown) == 1 and thrown[0]["script"] == model and "TypeError" in thrown[0]["message"], (
        _msg(result["diagnostics"]))


def test_a_name_a_zero_delay_timer_defines_is_filed_after_the_next_script(page_scripts, load_dir):
    """A browser runs a script's zero-delay timers once it has loaded, but may
    run them only once the next script has loaded too (a script fetched
    ahead runs without a wait). So a name only such a timer defines is read
    early by the script that queued the timer and by the next one (Group
    68.10: it counted as defined once its own script ended, so the next
    script's read passed and the queuer's own read counted as its own). Fakes
    with names of their own, between two FCC modules: the queuer, the next
    script, the next script's own zero-delay timer, and the one after."""
    queuer = "FAKE queueing a timer that defines fakeQueuedName"
    nxt = "FAKE right after it reading fakeQueuedName"
    later = "FAKE two after it reading fakeQueuedName"
    page = with_fake(page_scripts,
                     "if (window.fakeQueuedName) {}\n"
                     "setTimeout(() => { window.fakeQueuedName = 1; }, 0);\n"
                     "setTimeout(() => { if (window.fakeQueuedName) {} }, 0);",
                     queuer, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "if (window.fakeQueuedName) {}\n"
                           "setTimeout(() => { if (window.fakeQueuedName) {} }, 0);", nxt, after=queuer)
    page = with_fake(page, "if (window.fakeQueuedName) {}", later, after=nxt)
    result = run_page(page, load_dir, "timer-filed-after-next")
    assert result["errors"] == [] and result["diagnostics"] == [], _msg(result["errors"], result["diagnostics"])
    assert result["definers"].get("fakeQueuedName") == queuer, _msg(result["definers"].get("fakeQueuedName"))
    assert _early(result) == {(queuer, "fakeQueuedName", queuer), (nxt, "fakeQueuedName", queuer)}, _msg(
        "Only the queuer's and the next script's load-time reads are early (not the next script's own "
        "zero-delay timer, nor the script after it).", result["early_reads"])
    assert "fakeQueuedName" in result.get("timer_names", []), _msg(result.get("timer_names"))
    by = {r["reader"]: r for r in result["early_reads"]}
    assert by[queuer]["at"].startswith(queuer + ":1:") and by[nxt]["at"].startswith(nxt + ":1:"), _msg(by)
    problems = early_read_problems(result, ALLOWED_EARLY_READS)
    assert len(problems) == 2, _msg(problems)
    own = next(p for p in problems if p.startswith(f"  - {queuer} "))
    after = next(p for p in problems if p.startswith(f"  - {nxt} "))
    assert "only a zero-delay timer it queues defines fakeQueuedName" in own, _msg(own)
    assert (f"only a zero-delay timer {queuer} queues defines fakeQueuedName" in after
            and f"only once {nxt} has loaded too" in after), _msg(after)
    # A name the queuer defines in its own code, outside a timer, is no timer's
    # name: the next script reads it as before.
    page = with_fake(page_scripts, "window.fakePlainName = 1;\nsetTimeout(() => {}, 0);", queuer,
                     after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "if (window.fakePlainName) {}", nxt, after=queuer)
    result = run_page(page, load_dir, "timer-plain-name")
    assert _early(result) == set() and "fakePlainName" not in result.get("timer_names", []), _msg(
        result["early_reads"], result.get("timer_names"))


def test_a_timer_queued_by_a_timer_defines_after_the_next_script_too(page_scripts, load_dir):
    """A zero-delay timer a script's zero-delay timer queues runs with them
    (up to two rounds), so the name it defines is filed after the next script
    as well, and a promise callback's name is the script's own (it runs at
    the microtask checkpoint right after the script)."""
    queuer = "FAKE queueing a nested timer"
    nxt = "FAKE right after it reading both names"
    page = with_fake(page_scripts,
                     "setTimeout(() => { setTimeout(() => { window.fakeNestedQueued = 1; }, 0); }, 0);\n"
                     "Promise.resolve().then(() => { window.fakePromised = 1; });",
                     queuer, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "if (window.fakeNestedQueued) {}\nif (window.fakePromised) {}", nxt, after=queuer)
    result = run_page(page, load_dir, "timer-nested")
    assert result["errors"] == [] and result["diagnostics"] == [], _msg(result["errors"], result["diagnostics"])
    assert _early(result) == {(nxt, "fakeNestedQueued", queuer)}, _msg(result["early_reads"])
    assert result.get("timer_names", []).count("fakeNestedQueued") == 1, _msg(result.get("timer_names"))
    assert "fakePromised" not in result.get("timer_names", []), _msg(result.get("timer_names"))


def test_the_next_scripts_own_write_of_a_timer_name_is_its_own(page_scripts, load_dir):
    """The third pass runs a zero-delay timer only once the next script has
    loaded, as a browser may, so the next script's own write of a name the
    timer sets is its value until the timer runs (Group 68's review, E1: the
    late order was emulated, its own write was held too, so it read back
    undefined, threw where nothing read it, and every read after the throw
    went unjudged). The namespace idiom is one early read, and a later
    script's name read after it is still judged."""
    queuer = "FAKE queueing a timer that makes fakeShared and fakeNs"
    nxt = "FAKE right after it writing them itself"
    last = "FAKE defining fakeLater"
    page = with_fake(page_scripts,
                     "setTimeout(() => { window.fakeShared = 1; window.fakeNs = window.fakeNs || {}; "
                     "fakeNs.a = 1; }, 0);", queuer, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "window.fakeShared = 2;\n"
                           "if (window.fakeShared !== 2) throw new Error('lost its own value');\n"
                           "window.fakeNs = window.fakeNs || {};\n"
                           "fakeNs.b = 2;\n"
                           "if (window.fakeLater) {}", nxt, after=queuer)
    page = with_fake(page, "window.fakeLater = 1;", last, after=nxt)
    result = run_page(page, load_dir, "timer-name-own-write")
    assert result["errors"] == [] and result.get("errors_pass3") == [], _msg(result["errors"], result.get("errors_pass3"))
    assert _early(result) == {(nxt, "fakeNs", queuer), (nxt, "fakeLater", last)}, _msg(
        "Only the idiom's read of fakeNs and the read of a later script's name are early (not the next "
        "script's read of its own fakeShared).", result["early_reads"])
    assert late_timer_problems(result) == [], _msg(late_timer_problems(result))


def test_a_namespace_a_timer_and_the_next_script_both_make_keeps_both_members(page_scripts, load_dir):
    """A zero-delay timer and the next script that each run `X = X || {}` and add
    a member leave both members whichever runs first, so a later script's call
    of the timer's member works (the check of the review's fixes, K3: pass 2
    ran the timer early and held what it set from the next script, then
    dropped it when that script set the name itself, so the later script
    threw there, a red nothing could allow). The third pass runs the timer
    once the next script has loaded; nothing is held or replayed. The next
    script's guarded read of the name is the one early read."""
    queuer = "FAKE queueing a timer that adds fakeNsK3.init"
    nxt = "FAKE right after it adding fakeNsK3.other"
    last = "FAKE calling fakeNsK3.init"
    page = with_fake(page_scripts, "setTimeout(() => { window.fakeNsK3 = window.fakeNsK3 || {}; "
                     "fakeNsK3.init = () => 1; }, 0);", queuer, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "window.fakeNsK3 = window.fakeNsK3 || {};\nfakeNsK3.other = 2;", nxt, after=queuer)
    page = with_fake(page, "if (fakeNsK3.init() !== 1 || fakeNsK3.other !== 2) throw new Error('lost a member');",
                     last, after=nxt)
    result = run_page(page, load_dir, "timer-shared-namespace")
    assert result["errors"] == [] and result.get("errors_pass3") == [], _msg(result["errors"], result.get("errors_pass3"))
    assert late_timer_problems(result) == [], _msg(late_timer_problems(result))
    assert _early(result) == {(nxt, "fakeNsK3", queuer)}, _msg(result["early_reads"])


def test_a_throw_only_a_late_zero_delay_timer_causes_is_reported(page_scripts, load_dir):
    """The next script calls a function only the script before it defines,
    in a zero-delay timer: fine when the timer runs first (the first pass), a
    throw when it runs once the next script has loaded (the third pass, as a
    browser may). The throw is its own failure (Group 68's review, E1), so
    allowing the early read can't hide it, nor a later name read after it."""
    queuer = "FAKE queueing a timer that defines fakeLateFn"
    nxt = "FAKE right after it calling fakeLateFn"
    page = with_fake(page_scripts, "setTimeout(() => { window.fakeLateFn = () => 1; }, 0);", queuer,
                     after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "fakeLateFn();", nxt, after=queuer)
    result = run_page(page, load_dir, "timer-late-throw")
    assert result["errors"] == [], _msg(result["errors"])
    assert [e["script"] for e in result.get("errors_pass3", [])] == [nxt], _msg(result.get("errors_pass3"))
    problems = late_timer_problems(result)
    assert len(problems) == 1 and problems[0].startswith(f"  - {nxt} throws while it loads"), _msg(problems)
    assert "(fakeLateFn: only a zero-delay timer of the script before it defines it)" in problems[0], _msg(problems)
    assert early_read_problems(result, {(nxt, "fakeLateFn"): "allowed, for this test"}) == [], _msg(result["early_reads"])


def test_a_timer_that_throws_only_once_the_next_script_has_loaded_is_reported(page_scripts, load_dir):
    """The end check of Group 68 (B9): the third pass runs each script's zero-delay timers
    once the next script has loaded, as a browser may, and threw their own throws away. A
    timer that calls into a namespace the next script replaces throws only in that order,
    and every name it would set after the throw goes unjudged. RED on e4e4d5c9: nothing
    reported it."""
    queuer = "FAKE defining fakeAppB9 and queueing a timer that calls fakeAppB9.init"
    nxt = "FAKE right after it replacing fakeAppB9"
    page = with_fake(page_scripts, "window.fakeAppB9 = { init() { return 1; } };\n"
                     "setTimeout(() => { fakeAppB9.init(); }, 0);", queuer, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "window.fakeAppB9 = { other: 1 };", nxt, after=queuer)
    result = run_page(page, load_dir, "timer-late-own-throw")
    assert result["errors"] == [] and result["diagnostics"] == [], _msg(result["errors"], result["diagnostics"])
    problems = late_timer_problems(result)
    assert len(problems) == 1, _msg(problems)
    assert problems[0].startswith(f"  - a zero-delay timer {queuer} queued while it loaded throws when it "
                                  f"runs only once the next script has loaded"), _msg(problems)
    assert "fakeAppB9.init is not a function" in problems[0], _msg(problems)


def test_titlebar_fit_takes_its_real_load_path(page_scripts, load_dir):
    """titlebar_fit.js, the one FCC module before inv_core.js, fits the title
    bar while it loads: the bar sits above its <script>. With a DOM that never
    found the bar, start() returned at once and a read there of a later
    script's name was never seen (review finding r2-3). A copy whose fit()
    reads, at the top of its try (the reviewer's mutation), window.
    fccTitleBarPrefs (titlebar_prefs.js), and at its last line window.
    fccTextSize (text_size.js): the last is reached only if matchMedia said
    one line, floor() read the count placeholders and natural() measured the
    title in its parent."""
    module = "js/modules/titlebar_fit.js"
    reads = {  # a line of fit() -> the read put before it
        "            bar.classList.remove(...ALL);\n":
            ("fccTitleBarPrefs", "js/modules/titlebar_prefs.js",
             "            const fakePrefs = window.fccTitleBarPrefs ? window.fccTitleBarPrefs.get() : null;\n"),
        "            if (!pending) remember(level);\n":
            ("fccTextSize", "js/modules/text_size.js", "            const fakeSize = window.fccTextSize;\n"),
    }
    src = (STATIC / module).read_text(encoding="utf-8")
    for line, (name, provider, read) in reads.items():
        assert src.count(line) == 1, (
            f"{module} no longer has the line {line.strip()!r}: point this proof at a line fit() runs at load.")
        src = src.replace(line, read + line)
    copy = load_dir / "tbfit.js"
    copy.write_text(src, encoding="utf-8")
    page = [dict(s, file=str(copy)) if s["name"] == module else s for s in page_scripts]
    result = run_page(page, load_dir, "tbfit")
    assert _early(result) == {(module, name, provider) for name, provider, _ in reads.values()}, _msg(
        _pinned("fccTitleBarPrefs and fccTextSize", "titlebar_prefs.js and text_size.js"), result["early_reads"])
    assert all("fit (" + module in r["at"] for r in result["early_reads"]), _msg(result["early_reads"])
    assert result["errors"] == [], _msg(result["errors"])


def test_a_script_sees_only_the_page_above_it(page_scripts, load_dir):
    """While a <head> script runs, document.body is null, and an element below
    a script's tag isn't there yet: both throw in a browser, and now in the
    canary (review finding r2-3). The same lookup once the element is parsed
    is fine."""
    boot = "templates/dashboard.html:25 (inline #fcc-title-bar-boot)"
    in_head = "FAKE <head> script using document.body"
    too_early = "FAKE <head> script looking up #fcc-shortcuts-overlay"
    after_it = "FAKE script after #fcc-shortcuts-overlay looking it up"
    lookup = "document.getElementById('fcc-shortcuts-overlay').addEventListener('click', function () {});"
    page = with_fake(page_scripts, "document.body.classList.add('fake');", in_head, after=boot)
    page = with_fake(page, lookup, too_early, after=in_head)
    page = with_fake(page, lookup, after_it, before="js/NoSleep.min.js")
    result = run_page(page, load_dir, "fake-dom-position")
    assert [(e["script"], e["phase"]) for e in result["errors"]] == [(in_head, "run"), (too_early, "run")], (
        _msg(result["errors"]))
    assert all(e["message"].startswith("TypeError: Cannot read properties of null") for e in result["errors"]), (
        _msg(result["errors"]))


def test_a_selector_the_stub_cant_read_answers_null_only_when_nothing_could_match(page_scripts, load_dir):
    """A selector the stub's query can't read (a pseudo-class such as
    :checked or :not(), :scope, + or ~) under an element it finds answered
    null, so code a browser runs fine threw, and the failure called that
    null real (review finding ra-1, the reviewer's three shapes). Now it
    answers a dummy element. Each fake runs after titlebar_prefs.js, where
    the page above holds the search panel with its checked radio and the
    title bar with its brand, and first proves the outer element is found."""
    fakes = {
        "FAKE reading the search panel's default type at load": (
            "(function () {\n"
            "  const panel = document.querySelector('.fcc-offcanvas-search');\n"
            "  if (!panel) throw new Error('no search panel above this script');\n"
            "  const t = panel.querySelector('input[name=\"global-search-type\"]:checked').value;\n"
            "})();"),
        "FAKE :not() under the title bar": (
            "(function () {\n"
            "  const bar = document.querySelector('.fcc-titlebar');\n"
            "  if (!bar) throw new Error('no title bar above this script');\n"
            "  bar.querySelector('.navbar-brand:not(.fake-x)').setAttribute('data-fake', '1');\n"
            "})();"),
        "FAKE :scope under the title bar": (
            "(function () {\n"
            "  const bar = document.querySelector('.fcc-titlebar');\n"
            "  if (!bar) throw new Error('no title bar above this script');\n"
            "  bar.querySelector(':scope .navbar-brand').classList.add('fake');\n"
            "})();"),
    }
    page = page_scripts
    for fake, code in fakes.items():
        page = with_fake(page, code, fake, after="js/modules/titlebar_prefs.js")
    result = run_page(page, load_dir, "fake-unreadable-selectors")
    assert load_error_problems(result) == [], "\n".join(load_error_problems(result))
    assert result["early_reads"] == [] and result["diagnostics"] == [], _msg(result)


def test_a_null_from_the_dom_is_called_real_only_where_it_is(page_scripts, load_dir):
    """The load-error failure says a TypeError on null is real only for
    document.body in a <head> script or an element the templates put below
    the script; a query of an element only code the stub never runs would
    build (here a fetch answer), or of anything under a dummy, is the stub's
    limit (review finding ra-1). An element a script built and put in the
    page is found (Group 68.10)."""
    built = "FAKE building an element and querying it"
    fetched = "FAKE querying an element only a fetch answer would build"
    page = with_fake(page_scripts, "(function () {\n"
                                   "  const d = document.createElement('div');\n"
                                   "  d.id = 'fake-built';\n"
                                   "  document.body.appendChild(d);\n"
                                   "  document.querySelector('#fake-built').classList.add('x');\n"
                                   "})();", built, after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "(function () {\n"
                           "  fetch('/api/fake').then(() => { document.body.insertAdjacentHTML('beforeend', "
                           "'<i class=\"fake-fetched\"></i>'); });\n"
                           "  document.querySelector('.fake-fetched').classList.add('x');\n"
                           "})();", fetched, after=built)
    result = run_page(page, load_dir, "fake-built-query")
    assert [e["script"] for e in result["errors"]] == [fetched], _msg(result["errors"])
    with pytest.raises(AssertionError) as red:
        test_every_script_loads_without_throwing(result)
    words = " ".join(str(red.value).split())
    assert "is real only when it is document.body read in a <head> script" in words, _msg(words)
    assert "a limit of the stub" in words and "only code the stub never runs would build" in words, _msg(words)
    assert "is real: the stub's DOM" not in words, _msg(words)


def test_the_stub_finds_what_scripts_build(tmp_path):
    """The stub's queries walked only the templates' elements, and innerHTML
    and insertAdjacentHTML built nothing (Group 68.10). On a made-up page,
    each check a throw from inside the page's own script: createElement and
    appendChild; innerHTML read into nested elements with their attributes;
    insertAdjacentHTML at each position; a dummy's subtree; getElementById of
    an element a script put in; a fragment's children; a deep cloneNode; a
    <template>'s content, outside the page; a <textarea>'s text skipped; and
    what a script took out, or never put in, never found."""
    templates = _templates(tmp_path, {"page.html": (
        "<!DOCTYPE html>\n<html><head></head>\n<body>\n"
        "<div id=\"host\"><span class=\"own\">x</span></div>\n"
        "<script>\n(function () {\n"
        "  const host = document.getElementById('host');\n"
        "  const made = document.createElement('section');\n"
        "  made.className = 'made';\n"
        "  host.appendChild(made);\n"
        "  if (document.querySelector('section.made') !== made) throw new Error('createElement + appendChild');\n"
        "  if (host.querySelector('#host > .made') !== made) throw new Error('a child selector to a built element');\n"
        "  made.innerHTML = '<ul class=\"list\"><li data-k=\"1\">a</li><li data-k=2 class=\"two\">b<br>c</li></ul>'\n"
        "    + '<!' + '-- <p class=\"commented\"></p> --' + '><input id=\"typed\" value=\"&quot;q&amp;\" disabled>';\n"
        "  if (document.querySelectorAll('.made li').length !== 2) throw new Error('innerHTML: nested elements');\n"
        "  if (document.querySelector('li.two').getAttribute('data-k') !== '2') throw new Error('an unquoted value');\n"
        "  if (!document.querySelector('ul.list > li[data-k=\"1\"]')) throw new Error('innerHTML: > and an attribute');\n"
        "  if (document.querySelector('.commented')) throw new Error('a comment read as HTML');\n"
        "  const typed = document.getElementById('typed');\n"
        "  if (!typed || typed.getAttribute('value') !== '\"q&' || !typed.disabled) throw new Error('getElementById, entities, a flag');\n"
        "  if (typed.parentNode !== made || made.children.length !== 2) throw new Error('a void element closed itself');\n"
        "  host.insertAdjacentHTML('beforeend', '<b class=\"end\"></b>');\n"
        "  host.insertAdjacentHTML('afterbegin', '<b class=\"start\"></b>');\n"
        "  made.insertAdjacentHTML('beforebegin', '<b class=\"before\"></b>');\n"
        "  made.insertAdjacentHTML('afterend', '<b class=\"after\"></b><b class=\"after2\"></b>');\n"
        "  const order = Array.from(host.querySelectorAll('b')).map((b) => b.className).join(' ');\n"
        "  if (order !== 'start before after after2 end') throw new Error('insertAdjacentHTML order: ' + order);\n"
        "  const dummy = document.getElementById('fake-not-in-any-template');\n"
        "  if (!dummy || dummy.isConnected) throw new Error('an id the page lacks: no dummy');\n"
        "  if (dummy.querySelector('.inside') !== null) throw new Error('an empty dummy found something');\n"
        "  dummy.innerHTML = '<p><a class=\"inside\" href=\"#\">in</a></p>';\n"
        "  if (!dummy.querySelector('p > a.inside')) throw new Error('a dummy\\'s subtree');\n"
        "  if (document.querySelector('a.inside') !== null) throw new Error('a detached dummy\\'s subtree is in the page');\n"
        "  const frag = document.createDocumentFragment();\n"
        "  const one = document.createElement('em'); one.id = 'frag-one'; frag.appendChild(one);\n"
        "  frag.appendChild(document.createElement('em'));\n"
        "  made.appendChild(frag);\n"
        "  if (document.getElementById('frag-one')?.parentNode !== made || made.querySelectorAll('em').length !== 2)\n"
        "    throw new Error('a fragment\\'s children');\n"
        "  const copy = made.cloneNode(true);\n"
        "  if (copy.querySelectorAll('li').length !== 2 || copy.isConnected) throw new Error('a deep clone');\n"
        "  if (made.cloneNode().children.length !== 0) throw new Error('a shallow clone');\n"
        "  const tpl = document.createElement('template');\n"
        "  tpl.innerHTML = '<div class=\"from-template\"><i></i></div>';\n"
        "  host.appendChild(tpl);\n"
        "  if (document.querySelector('.from-template') !== null) throw new Error('a template\\'s content is in the page');\n"
        "  const first = tpl.content.firstElementChild;\n"
        "  if (!first || first.className !== 'from-template' || !first.querySelector('i')) throw new Error('template content');\n"
        "  host.insertAdjacentHTML('beforeend', '<textarea><b class=\"in-text\"></b></textarea><b class=\"after-text\"></b>');\n"
        "  if (document.querySelector('.in-text') || !document.querySelector('.after-text')) throw new Error('a textarea\\'s text');\n"
        "  made.innerHTML = '';\n"
        "  if (document.querySelector('li') !== null || document.getElementById('typed') === typed) throw new Error('replaced, still found');\n"
        "  document.createElement('div').innerHTML = '<p id=\"never-put-in\"></p>';\n"
        "  const nowhere = document.getElementById('never-put-in');\n"
        "  if (!nowhere || nowhere.isConnected || nowhere.tagName !== 'DIV') throw new Error('never put in, but found');\n"
        "  host.querySelector('.own').remove();\n"
        "  if (document.querySelector('.own') !== null) throw new Error('a removed element of the templates was found');\n"
        "})();\n</script>\n"
        "</body></html>\n")})
    scripts = read_page_scripts(templates, tmp_path / "static", "page.html")
    result = run_page(scripts, tmp_path, "built-dom")
    assert result["errors"] == [], _msg(result["errors"])


STUB_AS_A_BROWSER = r"""
(function () {
  const fail = (what) => { throw new Error(what); };
  const classes = (list) => Array.from(list).map((e) => e.className).join(' ');
  // E3: nodes put beside one of the templates' own elements keep their order,
  // and afterbegin, prepend and before() go before the templates' own.
  const host = document.getElementById('host');
  const anchor = document.getElementById('anchor');
  const own2 = host.querySelector('.own2');
  anchor.insertAdjacentHTML('afterend', '<b class="a"></b><b class="b"></b>');
  if (classes(host.querySelectorAll('b')) !== 'a b') fail('afterend: ' + classes(host.querySelectorAll('b')));
  const x1 = document.createElement('i'); x1.className = 'x1';
  const x2 = document.createElement('i'); x2.className = 'x2';
  own2.after(x1, x2);
  if (own2.nextElementSibling !== x1 || x1.nextElementSibling !== x2) fail('after(x1, x2)');
  host.insertAdjacentHTML('afterbegin', '<u class="first"></u>');
  if (host.firstElementChild.className !== 'first') fail('afterbegin: ' + host.firstElementChild.className);
  if (host.querySelector('span, u').tagName !== 'U') fail('afterbegin: not first in document order');
  const p1 = document.createElement('p'); p1.className = 'p1';
  const p2 = document.createElement('p'); p2.className = 'p2';
  host.prepend(p1, p2);
  if (host.children[0] !== p1 || host.children[1] !== p2) fail('prepend(p1, p2)');
  const y = document.createElement('em'); y.className = 'y';
  anchor.before(y);
  if (anchor.previousElementSibling !== y) fail('before()');
  // E4: innerHTML reads back what the element holds now.
  const box = document.getElementById('box');
  box.innerHTML = '<ul class="u"><li class="a"></li></ul>';
  const ul = box.querySelector('ul');
  if (ul.innerHTML !== '<li class="a"></li>') fail('read back: ' + ul.innerHTML);
  ul.innerHTML += '<li class="b"></li>';
  if (classes(box.querySelectorAll('li')) !== 'a b') fail('+=: ' + classes(box.querySelectorAll('li')));
  box.innerHTML = '<i class="old"></i>';
  box.textContent = '';
  box.innerHTML += '<i class="new"></i>';
  if (classes(box.querySelectorAll('i')) !== 'new') fail('textContent, then +=');
  box.innerHTML = '<i class="old"></i>';
  box.replaceChildren();
  box.innerHTML += '<i class="new"></i>';
  if (classes(box.querySelectorAll('i')) !== 'new') fail('replaceChildren, then +=');
  box.innerHTML = '';
  const em = document.createElement('em'); em.className = 'appended';
  box.appendChild(em);
  box.innerHTML += '<i class="new"></i>';
  if (classes(box.children) !== 'appended new') fail('appendChild, then +=: ' + classes(box.children));
  const tpl = document.getElementById('tpl');
  tpl.innerHTML += '<i class="added"></i>';
  if (!tpl.querySelector('span.kept') || tpl.lastElementChild.className !== 'added') fail('+= on a template element');
  box.textContent = 'a<b & c';
  if (box.innerHTML !== 'a&lt;b &amp; c') fail('text read back: ' + box.innerHTML);
  // E5: a script's HTML read as the HTML tokenizer reads it.
  box.innerHTML = '<span class="first" class="second"></span>';
  if (box.firstElementChild.className !== 'first') fail('a repeated attribute');
  box.innerHTML = '<noscript><b id="ns-b"></b></noscript><b class="after-ns"></b>';
  if (box.querySelector('#ns-b') || !box.querySelector('.after-ns')) fail('noscript holds text');
  box.innerHTML = '<param name=a><div class=after-param></div>';
  if (box.querySelector('.after-param').parentNode !== box) fail('param is void');
  box.innerHTML = '<b title=Derek\'s class="q1">x</b><i class="q2"></i><s class="q3" title=\'z\'></s>';
  const q1 = box.querySelector('b.q1');
  if (!q1 || q1.getAttribute('title') !== "Derek's" || box.querySelectorAll('i.q2, s.q3').length !== 2)
    fail('a quote opens a value only after =');
  box.innerHTML = '<a href=/x/><i class=in></i></a>';
  if (!box.querySelector('a > i.in')) fail('an unquoted value ending in /');
  box.innerHTML = '<div class=o></ div><p class=after></p></div>';
  if (!box.querySelector('div.o > p.after')) fail('</ div> is a comment');
  box.innerHTML = '<i data-x="a&hellip;" data-y="a&NBSP;" data-z="&#x41;&amp;"></i>';
  const refs = box.firstElementChild;
  if (refs.getAttribute('data-x') !== 'a…' || refs.getAttribute('data-y') !== 'a&NBSP;'
      || refs.getAttribute('data-z') !== 'A&') fail('character references');
  box.innerHTML = '<svg><path class="p1"/><path class="p2"/></svg><span class="s1"/><i class="s2"></i>';
  if (box.querySelector('path.p2').parentNode.tagName !== 'SVG') fail('/> closes a tag in an svg');
  if (!box.querySelector('span.s1 > i.s2')) fail('/> on an HTML element is ignored');
  // The check of the review's fixes (K5).
  box.innerHTML = '<!--><b class="c1"></b><!---><b class="c2"></b><!-- x --!><b class="c3"></b>';
  if (classes(box.querySelectorAll('b')) !== 'c1 c2 c3') fail("a comment's ends: " + classes(box.querySelectorAll('b')));
  box.innerHTML = '<i data-a="&#65" data-b="&#x41x" data-c="&#0;" data-d="&#128;" data-e="&#x110000;"'
    + ' data-f="&#xD800;" data-g="&#129;" data-h="&#;"></i>';
  const nums = box.firstElementChild;
  const numbered = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'].map((k) => nums.getAttribute('data-' + k)).join('|');
  if (numbered !== 'A|Ax|\uFFFD|\u20AC|\uFFFD|\uFFFD|\u0081|&#;') fail('numeric references: ' + JSON.stringify(numbered));
  box.innerHTML = '<image class="im"><b class="after-image"></b><svg><image class="svg-image"></image></svg>';
  if (box.querySelector('.im').tagName !== 'IMG' || box.querySelector('.after-image').parentNode !== box)
    fail('<image> is an <img>');
  if (box.querySelector('.svg-image').tagName !== 'IMAGE') fail("an <svg>'s <image> stays one");
  box.innerHTML = '<plaintext><b class="in-plaintext"></b>';
  if (box.querySelector('.in-plaintext')) fail('<plaintext> holds the rest as text');
  box.innerHTML = '<svg><foreignObject><textarea><b class="in-textarea"></b></textarea>'
    + '<div class="fo"/><i class="in-fo"></i></foreignObject><title><div class="t"/><i class="in-t"></i></title></svg>';
  if (box.querySelector('.in-textarea')) fail('a <textarea> in a <foreignObject> holds text');
  if (!box.querySelector('div.fo > i.in-fo')) fail('/> in a <foreignObject> is ignored, as in HTML');
  if (!box.querySelector('div.t > i.in-t')) fail("/> in an <svg>'s <title> is ignored, as in HTML");
})();
"""


def test_the_stub_places_and_reads_html_as_a_browser_does(tmp_path):
    """The review of Group 68 (E3, E4, E5), each check a throw from inside the
    page's own script: nodes put beside one of the templates' own elements keep
    their order, and afterbegin, prepend and before() go before the templates'
    own children; innerHTML reads back what the element holds now, so += keeps
    what is there and nothing else; and a script's HTML is read as the HTML
    tokenizer reads it (a repeated attribute's first value, a quote only after
    '=', <noscript>'s text, a void <param>, an unquoted value ending in '/',
    `</ x>`, named references by their case, /> only in an <svg>; and since the
    check of the review's fixes, K5: a comment's ends, numeric references
    without their ';' and their replacements, <image>, <plaintext>, and HTML
    in an <svg>'s <foreignObject> and <title>)."""
    templates = _templates(tmp_path, {"page.html": (
        "<!DOCTYPE html>\n<html><head></head>\n<body>\n"
        "<div id=\"host\"><span id=\"anchor\">x</span><span class=\"own2\">y</span></div>\n"
        "<div id=\"tpl\"><span class=\"kept\">k</span></div>\n"
        "<div id=\"box\"></div>\n"
        "<script>" + STUB_AS_A_BROWSER + "</script>\n"
        "</body></html>\n")})
    scripts = read_page_scripts(templates, tmp_path / "static", "page.html")
    result = run_page(scripts, tmp_path, "stub-as-a-browser")
    assert result["errors"] == [], _msg(result["errors"])




def test_the_template_reader_closes_at_slash_only_in_an_svg_and_ends_a_comment_as_a_browser(tmp_path):
    """A browser ignores '/>' on an HTML element: `<div id="a"/>` stays open and holds what
    follows it, while an <svg>'s <path/>, and an <svg/> itself, close at once, and an HTML
    element in the <svg>'s <foreignObject> ignores it again (the check of the review's
    fixes, K5: the template reader closed every element at '/>', the rule E5 gave only
    the stub's own reader). A comment ends at '-->' or '--!>', and at once for '<!-->' and
    '<!--->': read to the next '-->', the page's script was lost."""
    templates = _templates(tmp_path, {"page.html": (
        "<!DOCTYPE html>\n<html><head></head>\n<body>\n"
        "<div id=\"a\"/><span id=\"b\"></span>\n"
        "<svg id=\"s\"><path id=\"p\"/><g id=\"g\"></g>"
        "<foreignObject id=\"fo\"><div id=\"d\"/><i id=\"i\"></i></foreignObject></svg>\n"
        "<svg id=\"s2\"/><em id=\"e\"></em>\n"
        "<!--><u id=\"c1\"></u><!---><u id=\"c2\"></u><!-- x --!><u id=\"c3\"></u>\n"
        "<script>window.x = 1;</script>\n"
        "</body></html>\n")})
    scripts = read_page_scripts(templates, tmp_path / "static", "page.html")
    assert len(scripts) == 1, _msg(scripts)
    elements = scripts[0]["dom"]["elements"]
    at = {e["attrs"]["id"]: k for k, e in enumerate(elements) if e["attrs"].get("id")}
    parents = {name: elements[k]["parent"] for name, k in at.items()}
    want = {"a": scripts[0]["dom"]["body"], "b": at["a"], "s": at["a"], "p": at["s"], "g": at["s"], "fo": at["s"],
            "d": at["fo"], "i": at["d"], "s2": at["a"], "e": at["a"], "c1": at["a"], "c2": at["a"], "c3": at["a"]}
    assert parents == want, _msg({name: (parents.get(name), want[name]) for name in want if parents.get(name) != want[name]})


def test_the_dom_by_position_on_a_made_up_page(tmp_path):
    """The positional DOM, checked from inside the page's own scripts (each
    throws if an answer is wrong): what a <head> script sees, ids and simple
    selectors by position, an element's own queries, a selector the stub can't
    read, a removed element, an id the templates lack, and matchMedia."""
    templates = _templates(tmp_path, {"page.html": (
        "<!DOCTYPE html>\n<html><head>\n<script>\n(function () {\n"
        "  if (document.body !== null) throw new Error('a <head> script saw a body');\n"
        "  if (document.getElementById('top') !== null) throw new Error('#top before the parser reached it');\n"
        "  if (!document.head || !document.documentElement) throw new Error('no <head> or <html>');\n"
        "  if (!document.getElementById('built-by-a-script')) throw new Error('an id the page lacks lost its dummy');\n"
        "})();\n</script>\n</head>\n<body>\n"
        "<div id=\"top\" class=\"bar main\" data-kind=\"x\">\n"
        "  <span class=\"brand\">FCC</span>\n"
        "  <p><button class=\"go\" type=\"button\" data-bs-target=\"#panel\">Go</button></p>\n"
        "</div>\n"
        "<script>\n(function () {\n"
        "  const top = document.getElementById('top');\n"
        "  if (!top || !top.isConnected || top.parentNode !== document.body) throw new Error('#top');\n"
        "  if (document.querySelector('.bar') !== top || document.querySelector('div.main.bar') !== top) throw new Error('classes');\n"
        "  const brand = top.querySelector('.brand');\n"
        "  if (!brand || brand.parentNode !== top || brand.closest('.bar') !== top) throw new Error('descendant');\n"
        "  if (!document.querySelector('#top > p > button.go[data-bs-target=\"#panel\"]')) throw new Error('child, attribute');\n"
        "  if (document.querySelector('#top > button') !== null) throw new Error('a grandchild matched >');\n"
        "  if (document.querySelectorAll('#top span, #top button').length !== 2) throw new Error('a selector list');\n"
        "  if (top.dataset.kind !== 'x' || top.className !== 'bar main') throw new Error('attributes');\n"
        "  top.dataset.fresh = 'y';\n"
        "  delete top.dataset.kind;\n"
        "  if (!document.querySelector('[data-fresh=\"y\"]') || document.querySelector('[data-kind]')) throw new Error('dataset');\n"
        "  if (document.getElementById('below') !== null || document.querySelector('#below')) throw new Error('#below early');\n"
        # A selector the stub can't read is judged by what it can read of it
        # (each part's last compound, its pseudo-classes left out): nothing
        # above matches that, null; something does, a dummy (review ra-1).
        "  const hover = document.querySelector('button:hover');\n"
        "  if (!hover || hover === document.querySelector('button.go') || hover.isConnected) throw new Error('unreadable, a match above: no dummy');\n"
        "  if (document.querySelector('button:hover') !== hover) throw new Error('unreadable: a new dummy each time');\n"
        "  if (!top.querySelector(':scope > span + p') || !top.querySelector('span ~ p:not(.x)')) throw new Error('unreadable + / ~ / :scope');\n"
        "  if (top.querySelector('span + .nothing-like-it') !== null || top.querySelector(':scope ~ i') !== null) throw new Error('unreadable + / ~, no match: not null');\n"
        "  if (document.querySelectorAll('button:hover').length !== 0) throw new Error('unreadable: querySelectorAll found something');\n"
        "  if (document.querySelector('#below:not(.x)') !== null) throw new Error('unreadable, only a match below: not null');\n"
        "  if (document.querySelector('.nothing-like-it:checked, i:hover') !== null) throw new Error('unreadable, no match: not null');\n"
        "  if (!brand.closest('.bar:not(.x)') || brand.closest('.bar:not(.x)') === top) throw new Error('unreadable closest: no dummy');\n"
        "  if (brand.closest('.nothing-like-it:not(.x)') !== null) throw new Error('unreadable closest, no match: not null');\n"
        "  if (top.matches('div:not(.x)')) throw new Error('unreadable matches said yes');\n"
        "  if (!document.querySelector('a[b=c i], p') ) throw new Error('unreadable even loosely: no dummy');\n"
        "  if (!matchMedia('(min-width: 992px)').matches || matchMedia('(max-width: 600px)').matches) throw new Error('media');\n"
        "  brand.remove();\n"
        "  if (top.querySelector('.brand') !== null) throw new Error('a removed element was found');\n"
        "})();\n</script>\n"
        "<template><div id=\"inert\"></div></template>\n"
        "<div id=\"below\"></div>\n"
        "<script>\n(function () {\n"
        "  if (!document.getElementById('below')) throw new Error('#below once parsed');\n"
        "})();\n</script>\n"
        "</body></html>\n")})
    scripts = read_page_scripts(templates, tmp_path / "static", "page.html")
    ats = [s["dom_at"] for s in scripts]
    assert len(ats) == 3 and ats[0] < ats[1] < ats[2], _msg(ats)
    result = run_page(scripts, tmp_path, "made-up-dom")
    assert result["errors"] == [], _msg(result["errors"])


def test_every_declarator_of_a_top_level_let_is_a_definer(page_scripts, load_dir):
    """`let a = ..., b = ...;` declares both names: a `typeof` of the second
    before its script is an early read, as one of the first is (review finding
    r2-6: only the first declarator used to be a definer)."""
    definer = "FAKE definer after titlebar_prefs.js: let fakeFirst = ..., fakeSecond = ..."
    reader = "FAKE reader before inv_core.js: typeof fakeSecond"
    page = with_fake(page_scripts, "let fakeFirst = function () {}, fakeSecond = function () {};", definer,
                     after="js/modules/titlebar_prefs.js")
    page = with_fake(page, "if (typeof fakeSecond === 'function') {}", reader, before="js/modules/inv_core.js")
    result = run_page(page, load_dir, "fake-second-declarator")
    assert _early(result) == {(reader, "fakeSecond", definer)}, _msg(result["early_reads"])
    assert result["definers"].get("fakeFirst") == definer and {"fakeFirst", "fakeSecond"} <= set(result["lexical"])
    assert result["errors"] == [], _msg(result["errors"])


# (source, names the declaration scan must find, names it must not)
DECLARATION_SHAPES = [
    ("let a1 = 1, b1 = 2;", {"a1", "b1"}, set()),
    ("const c1 = f(1, 2), d1 = [3, 4], e1 = { x: 1, y: 2 }, g1 = function () { return 1, 2; };",
     {"c1", "d1", "e1", "g1"}, {"x", "y"}),
    ("const { k1, l1: m1 = n(1, 2), ...o1 } = p, [q1, , r1 = 's,t'] = u;", {"k1", "m1", "o1", "q1", "r1"}, {"p"}),
    ("const v1 = 'a, w1 = 1', x1 = `${y1, 1}, z1 = 2`, aa1 = /, bb1 = [,]/g, cc1 = 1;",
     {"v1", "x1", "aa1", "cc1"}, {"w1", "y1", "z1", "bb1"}),
    ("let dd1 = cond\n  ? 1\n  : 2,\n  ee1 = 3\nfoo(ff1, gg1);", {"dd1", "ee1"}, {"ff1", "gg1"}),
    ("let hh1 = 1 // , ii1 = 2\n, jj1 = 3; /* , kk1 = 4 */", {"hh1", "jj1"}, {"ii1", "kk1"}),
    ("obj.let = 1; const ll1 = 1; class Mm1 extends Nn1 {}", {"ll1", "Mm1"}, {"Nn1"}),
    # Only a declaration outside every bracket can be top-level.
    ("for (const [oo1, pp1] of xs) {} function f() { const rr1 = 1; } { let ss1; } let qq1 = 1",
     {"qq1"}, {"oo1", "pp1", "rr1", "ss1"}),
    # Brackets that don't balance as read: every declaration's names, to be safe.
    ("function f() { const tt1 = 1; let uu1 = 1", {"tt1", "uu1"}, set()),
    ("function f() { const vv1 = 1; ) let ww1 = 1", {"vv1", "ww1"}, set()),
]


def test_an_own_reads_place_is_found_through_line_offsets_and_crlf(tmp_path):
    """Whether an own read sat in its declaration is told from stack frames,
    which count a template's lines from the template's top, add the column of
    the <script> tag's end on the script's first line only, and count a CRLF
    as one line end. On a made-up page: an inline script whose alias is on its
    first line, after the tag (its read ends that statement, so only the tag's
    column puts it inside), and whose own-value read is two lines down; and a
    file with CRLF line ends holding the same two shapes lower down."""
    templates = _templates(tmp_path, {"page.html": (
        "<html><head></head><body>\n<p>x</p>\n"
        "<script>  let fakeA = window.fakeA;\n  let fakeSecond = 1;\n  if (window.fakeSecond) {}\n</script>\n"
        "<script src=\"{{ url_for('static', filename='js/crlf.js') }}\"></script>\n"
        "<script>window.fakeA = 1; window.fakeSecond = fakeSecond;\n"
        "  window.fakeCrlfAlias = 1; window.fakeCrlfOwn = fakeCrlfOwn;</script>\n"
        "</body></html>\n")})
    js = tmp_path / "static" / "js"
    js.mkdir(parents=True)
    (js / "crlf.js").write_bytes(b"// CRLF line ends\r\nvar pad = 1;\r\nlet fakeCrlfAlias = window.fakeCrlfAlias;\r\n"
                                 b"let fakeCrlfOwn = 2;\r\nif (window.fakeCrlfOwn) {}\r\n")
    scripts = read_page_scripts(templates, tmp_path / "static", "page.html")
    result = run_page(scripts, tmp_path, "made-up-own-reads")
    assert result["errors"] == [], _msg(result["errors"])
    first, setter = scripts[0]["name"], scripts[2]["name"]
    got = {(r["reader"], r["name"], r["definer"], r["taken"]) for r in result["early_reads"]}
    assert got == {(first, "fakeA", setter, True), (first, "fakeSecond", setter, False),
                   ("js/crlf.js", "fakeCrlfAlias", setter, True), ("js/crlf.js", "fakeCrlfOwn", setter, False)}, (
        _msg(result["early_reads"]))


def test_the_declaration_scan_finds_every_declarator_and_skips_literals(load_dir):
    """The scan (DRIVER_JS's declaredNames) lists the names V8 is then asked
    about. Over-inclusion costs a probe; a miss hides a definer. A comma inside
    a string, template literal, comment or regular expression starts no
    declarator, and a line break ends a declaration only where JavaScript's
    automatic semicolon insertion would."""
    found = declared_names([src for src, _, _ in DECLARATION_SHAPES], load_dir)
    for (src, must, must_not), names in zip(DECLARATION_SHAPES, found):
        assert must <= set(names), f"{src!r}: missed {sorted(must - set(names))} (found {names})"
        assert not (must_not & set(names)), f"{src!r}: took {sorted(must_not & set(names))} for declared names"


def test_a_stub_copy_of_a_page_name_is_reported(page_scripts, load_dir):
    """A stand-in for showToast in the stub, as someone might add to get a
    script to load, is caught: inv_core.js sets showToast on window too."""
    stub = STUB_JS.replace("  g.navigator = {", "  g.showToast = noop;\n  g.navigator = {", 1)
    assert stub != STUB_JS
    result = run_page(page_scripts, load_dir, "stub-copy", stub=stub)
    assert [(o["name"], o["script"]) for o in result["stub_overlaps"]] == [("showToast", "js/modules/inv_core.js")], _msg(
        _pinned("showToast", "js/modules/inv_core.js"), result["stub_overlaps"])
    # And the copy did hide the name: with it, nothing is planted for showToast.
    assert "showToast" not in result["definers"]


# ---------------------------------------------------------------------------
# The template reader on made-up pages
# ---------------------------------------------------------------------------

def _templates(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        p = root / "templates" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root / "templates"


def test_the_reader_follows_includes_and_skips_what_never_runs(tmp_path):
    templates = _templates(tmp_path, {
        "page.html": (
            '<html><head>\n'                                                                    # 1
            '<script id="boot">\n'                                                              # 2
            '  var booted = 1;\n'                                                               # 3
            '</script>\n'                                                                       # 4
            "<!-- <script src=\"{{ url_for('static', filename='js/gone.js') }}\"></script> -->\n"  # 5
            "{# <script src=\"{{ url_for('static', filename='js/gone2.js') }}\"></script>\n"    # 6
            '   still the Jinja comment #}\n'                                                    # 7
            '</head><body>\n'                                                                   # 8
            '{%- include "parts/libs.html" -%}\n'                                               # 9
            '<script type="application/json" id="data">{"a": 1}</script>\n'                     # 10
            '<template><script>var inert = 1;</script></template>\n'                            # 11
            '<textarea><script>var text = 1;</script></textarea>\n'                             # 12
            '<script>\n'                                                                        # 13
            '  const FROM_SERVER = "{{ server_url }}";\n'                                       # 14
            "  window.flag = {{ 'true' if on\n"                                                 # 15
            "     else 'false' }};\n"                                                           # 16
            '  window.after = 1;\n'                                                              # 17
            '</script>\n'                                                                       # 18
            '</body></html>\n'),
        "parts/libs.html": (
            '<script src="https://cdn.jsdelivr.net/npm/sweetalert2@11"></script>\n'
            "<script src=\"{{ url_for('static', filename='js/modules/a.js') }}?v=1.2\"></script>\n"),
    })
    scripts = read_page_scripts(templates, tmp_path / "static", "page.html")
    assert [s["name"] for s in scripts] == [
        "templates/page.html:2 (inline #boot)",
        "https://cdn.jsdelivr.net/npm/sweetalert2@11",
        "js/modules/a.js",
        "templates/page.html:13 (inline)",
    ]
    assert [s["kind"] for s in scripts] == ["inline", "cdn", "file", "inline"]
    assert scripts[1]["globals"] == list(CDN_GLOBALS["sweetalert2"])
    assert scripts[2]["where"] == "templates/parts/libs.html:2"
    assert scripts[2]["file"] == str(tmp_path / "static" / "js" / "modules" / "a.js")
    tail = scripts[3]
    assert "{{" not in tail["code"] and 'FROM_SERVER = "null"' in tail["code"] and "window.flag = null\n" in tail["code"]
    # Its first line is template line 13, and each later line keeps its number.
    assert tail["lineOffset"] == 12
    assert tail["code"].split("\n")[4] == "  window.after = 1;"


def test_the_reader_reads_a_tag_as_the_browser_does_once_jinja_has_rendered(tmp_path):
    """A '>' inside Jinja in a tag ({% if n > 0 %}, {{ a if n > 0 else b }})
    doesn't end the tag, and a quote opens a quoted value only right after
    '=': an apostrophe in an unquoted value (alt=Derek's) is a plain
    character, as the HTML tokenizer reads it, and so is a stray quote where
    an attribute's name would start (review finding ra-5: each ran on to the
    next such quote and swallowed the <script> in between). A {{ ... }}
    outside a tag is text, whatever it holds."""
    templates = _templates(tmp_path, {"page.html": (
        "<html><body>\n"                                                                          # 1
        "<p><img alt=Derek's>\n"                                                                  # 2
        "<script>var a = 1;</script>\n"                                                           # 3
        "<span>it's here {{ n<b }}</span></p>\n"                                                  # 4
        "<div data-n=\"{{ 1 if n > 0 else 0 }}\" class={{ 'a' if n > 0 else 'b' }}>x</div>\n"     # 5
        "<li {% if x.n > 0 %}class=\"ok\"{% endif %} title=\"{{ \"a>b\" }}\">row</li>\n"         # 6
        "<a href=/x/ data-x=a=\"b\">y</a><br/>\n"                                                 # 7
        "<i class=\"c\" \">z</i>\n"                                                               # 8
        "<script src=\"{{ url_for('static', filename='js/x.js') }}\"></script>\n"                # 9
        "<script>var b = 2;</script>\n"                                                           # 10
        "</body></html>\n")})
    scripts = read_page_scripts(templates, tmp_path / "static", "page.html")
    assert [s["name"] for s in scripts] == [
        "templates/page.html:3 (inline)", "js/x.js", "templates/page.html:10 (inline)"], _msg([s["name"] for s in scripts])
    els = scripts[0]["dom"]["elements"]
    tags = [e["tag"] for e in els]
    assert tags == ["html", "head", "body", "p", "img", "span", "div", "li", "a", "br", "i"], _msg(tags)
    attrs = {e["tag"]: e["attrs"] for e in els}
    assert attrs["img"] == {"alt": "Derek's"}, _msg(attrs["img"])
    assert attrs["div"] == {"data-n": "", "class": ""}, _msg(attrs["div"])
    assert attrs["li"] == {"class": "ok", "title": ""}, _msg(attrs["li"])
    assert attrs["a"] == {"href": "/x/", "data-x": 'a="b"'}, _msg(attrs["a"])
    assert attrs["i"] == {"class": "c", '"': ""}, _msg(attrs["i"])
    parent = {e["tag"]: els[e["parent"]]["tag"] for e in els if e["parent"] >= 0}
    assert parent["span"] == "p" and parent["div"] == "body" and parent["br"] == "body", _msg(parent)


def test_a_failure_names_its_template_line(tmp_path):
    """Node's stack frames point at the template's own lines, and a promise
    rejected while a script loads is charged to that script."""
    templates = _templates(tmp_path, {"page.html": (
        "<p>\n"                                        # 1
        "</p>\n"                                       # 2
        "<script>\n"                                   # 3
        "  var fine = 1;\n"                            # 4
        "  null.boom;\n"                               # 5
        "</script>\n"                                  # 6
        "<script>\n"                                   # 7
        "  (async () => { undefined.later; })();\n"    # 8
        "</script>\n")})
    result = run_page(read_page_scripts(templates, tmp_path / "static", "page.html"), tmp_path, "made-up")
    assert [(e["script"], e["phase"]) for e in result["errors"]] == [
        ("templates/page.html:3 (inline)", "run"), ("templates/page.html:7 (inline)", "promise")], _msg(result["errors"])
    assert "templates/page.html:5:" in result["errors"][0]["at"], _msg(result["errors"][0])
    assert "templates/page.html:8:" in result["errors"][1]["at"], _msg(result["errors"][1])


@pytest.mark.parametrize("files,words", [
    pytest.param({"page.html": "{% if on %}\n<script>var a = 1;</script>\n{% endif %}\n"},
                 "sits inside {% if %} at templates/page.html:1", id="script-in-if"),
    pytest.param({"page.html": "{%+ if on +%}\n<script>var a = 1;</script>\n{%- endif -%}\n"},
                 "sits inside {% if %} at templates/page.html:1", id="script-in-if-with-trim-marks"),
    pytest.param({"page.html": "{% for x in xs %}{% include 'part.html' %}{% endfor %}\n",
                  "part.html": "<script>var a = 1;</script>\n"},
                 "sits inside {% for %} at templates/page.html:1", id="include-in-for"),
    # A Jinja comparison inside a tag before the <script> (review finding ra-5).
    pytest.param({"page.html": "{% for x in xs %}<li {% if x.n > 0 %}class=\"ok\"{% endif %}>row</li>"
                               "<script>var a = 1;</script>{% endfor %}\n"},
                 "sits inside {% for %} at templates/page.html:1", id="script-in-for-after-a-comparison-in-a-tag"),
    pytest.param({"page.html": "{% if show %}\n<div {% if count >= 1 %}hidden{% endif %}>x</div>\n"
                               "<script>var a = 1;</script>\n{% endif %}\n"},
                 "sits inside {% if %} at templates/page.html:1", id="script-in-if-after-a-comparison-in-a-tag"),
    pytest.param({"page.html": "<div {% if on %}class=\"a\">\n<script>var a = 1;</script>\n{% endif %}</div>\n"},
                 "sits inside {% if %} at templates/page.html:1", id="script-after-an-if-opened-in-a-tag"),
    pytest.param({"page.html": "<div {% include 'part.html' %}>x</div>\n", "part.html": "class=\"a\"\n"},
                 "sits inside the <div> tag at templates/page.html:1", id="include-in-a-tag"),
    pytest.param({"page.html": "<script {% if on %}defer{% endif %} "
                               "src=\"{{ url_for('static', filename='js/a.js') }}\"></script>\n"},
                 "this <script>'s tag holds Jinja control flow", id="control-flow-in-a-script-tag"),
    pytest.param({"page.html": "<script>\n{% if on %}var a = 1;{% endif %}\n</script>\n"},
                 "holds Jinja control flow", id="control-flow-in-inline"),
    pytest.param({"page.html": "<script defer src=\"{{ url_for('static', filename='js/a.js') }}\"></script>\n"},
                 "<script defer>", id="defer"),
    pytest.param({"page.html": "<script async src=\"{{ url_for('static', filename='js/a.js') }}\"></script>\n"},
                 "<script async>", id="async"),
    pytest.param({"page.html": '<script type="module">var a = 1;</script>\n'},
                 '<script type="module">', id="module"),
    pytest.param({"page.html": '<script src="https://cdn.example.test/lib/fancy-lib.min.js"></script>\n'},
                 "teach the canary what it defines", id="unknown-cdn"),
    pytest.param({"page.html": '<script src="{{ asset_url }}"></script>\n'},
                 "where this one points", id="src-from-a-variable"),
    pytest.param({"page.html": "{% extends 'base.html' %}\n"}, "{% extends %}", id="extends"),
    # The end check of Group 68 (B8): Jinja runs a tag inside an HTML comment all the same, so
    # an {% if %} opened there decides whether the script loads, and an included template's own
    # comment can end this one and leave its script live. RED on e4e4d5c9: both read as plain.
    pytest.param({"page.html": "<!-- {% if on %} -->\n<script>var a = 1;</script>\n<!-- {% endif %} -->\n"},
                 "sits inside an HTML comment", id="if-in-an-html-comment"),
    pytest.param({"page.html": "<!-- {% include 'part.html' %} -->\n",
                  "part.html": "<!-- the part -->\n<script>var a = 1;</script>\n"},
                 "sits inside an HTML comment", id="include-in-an-html-comment"),
    # The check of the end check's fixes (N11): B8's rule held for a comment only. Jinja runs a
    # tag inside any span the reader skips (an inert element's content, a data block's body),
    # and a comment or an inert element a part leaves open runs on into what includes it.
    # RED on fbb20bef: each read as plain.
    pytest.param({"page.html": "<noscript>{% if on %}</noscript>\n<script>var a = 1;</script>\n"
                               "<noscript>{% endif %}</noscript>\n"},
                 "sits inside a <noscript>", id="if-in-a-noscript"),
    pytest.param({"page.html": "<title>{% for x in xs %}</title>\n<script>var a = 1;</script>\n"
                               "<title>{% endfor %}</title>\n"},
                 "sits inside a <title>", id="for-in-a-title"),
    pytest.param({"page.html": "<textarea>{% include 'part.html' %}</textarea>\n",
                  "part.html": "</textarea><script>var a = 1;</script><textarea>\n"},
                 "sits inside a <textarea>", id="include-in-a-textarea"),
    pytest.param({"page.html": '<script type="text/x-template">{% if on %}</script>\n<script>var a = 1;</script>\n'
                               '<script type="text/x-template">{% endif %}</script>\n'},
                 "sits inside a data block", id="if-in-a-data-block"),
    pytest.param({"page.html": "{% include 'open.html' %}{% include 'part.html' %}-->\n",
                  "open.html": "<!-- a comment this part leaves open\n",
                  "part.html": "<script>var a = 1;</script>\n"},
                 "has no end in templates/open.html", id="comment-left-open-in-a-part"),
    pytest.param({"page.html": "{% include 'open.html' %}<script>var a = 1;</script></noscript>\n",
                  "open.html": "<noscript>\n"},
                 "has no </noscript> in templates/open.html", id="noscript-left-open-in-a-part"),
])
def test_the_reader_refuses_what_it_cannot_model(tmp_path, files, words):
    templates = _templates(tmp_path, files)
    with pytest.raises(CanaryCannotRead) as raised:
        read_page_scripts(templates, tmp_path / "static", "page.html")
    assert words in str(raised.value), str(raised.value)
    assert _TEACH in str(raised.value), str(raised.value)
