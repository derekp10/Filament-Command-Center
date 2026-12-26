"""A value in an inline handler is a JS string first (Group 71.2).

FCC's page builds much of its HTML as text, with the click handlers in it:
`<a onclick="openManage('${id}')">`. The browser first decodes the attribute's
entities, then compiles what is left as JavaScript. So a value put between quotes
there is program text: a place called O'Brien's Shelf ended the string and the
button did nothing (Group 51's review found it with "Robin's Egg Blue"), an HTML
escape alone doesn't help (&#39; is decoded before the handler is compiled), and a
value typed as '); something(' would run. SpoolCardBuilder.jsArg(value)
(ui_builder.js; Printer Status's _jsArg is the same rule) writes the whole JS
string, its own quotes included, safe inside the attribute:

    onclick="openManage(${SpoolCardBuilder.jsArg(id)})"

This file is red on a value put between quotes instead. In static/js (not the
*.min.js bundles) and in the inline <script>s of the templates it reads every
string and template literal, a literal nested in a `${...}` too, for:

  1. a `${...}` inside a quoted JS string inside an inline handler attribute
     (onclick="f('${x}')", its quotes ' or " or ` or written as &quot; / &#39;,
     its attribute quoted either way or not at all);
  2. the same with the string joined by hand: a literal that ends inside a quoted
     string of an open handler and goes on with a + ('<a onclick="f(\\'' + x + ...);
  3. a handler's text built first and put in by name, onclick="${badgeClick}": every
     string given to a name used that way in that file (const / let / var or a later
     assignment, += and ??= too, either side of a ?:, ||, && or ??, a name given to that
     name, and a literal written in the attribute's own `${...}`) is read as handler text
     by the two rules above;
  4. el.setAttribute('onclick', ...) with anything but one plain literal. Nothing
     decodes entities there, so jsArg's own output would break it: use
     addEventListener.

In the templates' HTML it reads every inline handler outside a <script>, a <style>
and a comment for a Jinja value ({{ ... }}) inside a quoted JS string; a Jinja value
in a handler in an inline <script>'s literal counts as a `${...}` does.

A line that must keep such a value says why in a comment on it holding
`handler-arg-ok: <why>`: `// handler-arg-ok: ...` at the line's end, or, where the
line lies inside a template literal and that would be drawn on the page,
`/* handler-arg-ok: ... */` inside the `${...}` itself; in a template's HTML, a
comment in the handler or a Jinja comment on its line. A marker with no reason
doesn't count.

What it can't see:
  - a value put in with no quotes that isn't through jsArg: onclick="f(${x})" is
    right for a number (${item.id}) and broken for text, and the source doesn't say
    which x is;
  - a handler's text that comes from a function's answer, a parameter, an object's
    property (`${o.click}`), or a name given its value in another file;
  - a value that reaches a handler joined by hand outside its quotes, or whose quote opens
    in a later piece ('<a onclick="go(' + n + ', \\'' + id + ...);
  - the HTML around the handler: whether a value in the markup is escaped has no
    source rule, so each screen has a test (test_place_ids_escaped_71_js.py,
    test_card_free_text_escaped_js.py);
  - code given as text any other way: new Function(...), setTimeout('...'),
    href="javascript:...".
It over-reads two things: rule 3 goes by the name in the whole file, so a string given to
another variable of the same name is read as a handler too; and a regex holding a quote
inside a handler (/'/g) opens a string for it.
"""
from __future__ import annotations

import re

import pytest

import test_toolhead_types_one_list as js
from test_toolhead_types_one_list import _code, _Source, frontend_sources

MARKER = "handler-arg-ok:"
FIX = ("Pass it as ${SpoolCardBuilder.jsArg(value)} (ui_builder.js), with no quotes round it: it writes "
       "the whole JS string and keeps the attribute whole. Where the element is made by code, "
       "addEventListener needs no string at all (setAttribute('on...') decodes no entities, so "
       "jsArg is wrong there). A line that must keep it says why: handler-arg-ok: <why> (this file's "
       "docstring says where).")

HOLE = "\x00"        # one value put into the text: a ${...}, or a Jinja {{ ... }}
BLANK = "\x01"       # text that is nothing of the handler's (the rest of a {{ }}, a {% %})

# An event attribute: its name (never data-onclick, never a word ending in "on"), then
# its =. Every event's name has 3 letters or more after "on", which leaves out once=,
# only= and one=.
_ON = re.compile(r"(?<![\w-])on[a-z]{3,}\s*=\s*", re.IGNORECASE)
_SET_ATTRIBUTE = re.compile(r"\.setAttribute\(\s*(['\"`])on[a-z]{3,}\1\s*,\s*", re.IGNORECASE)
_QUOTES = {"&quot;": '"', "&#34;": '"', "&#x22;": '"', "&apos;": "'", "&#39;": "'", "&#x27;": "'",
           "&#96;": "`", "&#x60;": "`"}
_QUOTE_ENTITY = re.compile("|".join(_QUOTES), re.IGNORECASE)
_JINJA_VALUE = re.compile(r"\{\{.*?\}\}", re.DOTALL)
_NAME = re.compile(r"[A-Za-z_$][\w$]*\Z")
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": ""}


def _reason(comment: str) -> str:
    """What a comment says after the marker, '' when it has none or says nothing."""
    at = comment.find(MARKER)
    return comment[at + len(MARKER):].strip("*/#{} \t\r\n") if at >= 0 else ""


def _escape(text: str, at: int):
    """What the escape at text[at] ('\\') writes, and where the source goes on."""
    c = text[at + 1:at + 2]
    if c == "x":
        return chr(int(text[at + 2:at + 4], 16)), at + 4
    if c == "u" and text[at + 2:at + 3] == "{":
        end = text.index("}", at)
        return chr(int(text[at + 3:end], 16)), end + 1
    if c == "u":
        return chr(int(text[at + 2:at + 6], 16)), at + 6
    if c == "\r" and text[at + 2:at + 3] == "\n":
        return "", at + 3
    return "" if c == "\n" else _SIMPLE_ESCAPES.get(c, c), at + 2


class _Script(_Source):
    """A page script, lexed by the toolhead canary's lexer, with its literals read as
    the text they write."""

    def __init__(self, name: str, text: str, first_line: int = 1):
        super().__init__(name, text, first_line)
        self.jinja = name.startswith("templates/")
        self.excused = set()
        for kind, start, end in self.tokens:
            if kind == "comment" and _reason(self.text[start:end]):
                self.excused.add(self.line_of(self.text.index(MARKER, start)))
        self.written = {}                       # literal's start -> (its text, a position a character)
        self.holes = {}                         # position of a hole -> (start, end) of its expression
        self.is_code = bytearray(b"\x01" * (len(text) + 1))
        for kind, start, end in self.tokens:    # by start, so a literal inside a hole comes after it
            self.is_code[start:end] = bytes(end - start)
            if kind in ("str", "tpl"):
                self.written[start] = self._read(kind, start, end)

    def _read(self, kind, start, end):
        chars, at, i = [], [], start + 1
        while i < end - 1:
            c = self.text[i]
            if c == "\\":
                said, j = _escape(self.text, i)
                chars += said
                at += [i] * len(said)
                i = j
                continue
            j = None
            if kind == "tpl" and self.text.startswith("${", i):
                j = _code(self.text, i + 2, [], nested=True)
                self.holes[i] = (i + 2, j - 1)
                self.is_code[i + 2:j - 1] = b"\x01" * (j - 1 - (i + 2))
            elif self.jinja and self.text.startswith("{{", i):
                m = _JINJA_VALUE.match(self.text, i, end - 1)
                j = m.end() if m else None
            if j is not None:
                chars.append(HOLE)
                at.append(i)
                i = j
                continue
            chars.append(c)
            at.append(i)
            i += 1
        return "".join(chars), at

    def after(self, pos: int) -> int:
        """The next position that isn't a space or in a comment."""
        while pos < len(self.text):
            if self.text[pos].isspace():
                pos += 1
                continue
            end = next((e for k, s, e in self.tokens if k == "comment" and s == pos), None)
            if end is None:
                return pos
            pos = end
        return pos

    def literal_at(self, start: int):
        return next((t for t in self.tokens if t[1] == start and t[0] in ("str", "tpl")), None)


def _values(handler: str):
    """Read a handler's text (its values as HOLE): the places of the values inside a
    quoted string, those of the others, and whether the text ends inside a string."""
    quoted, bare, quote, k = [], [], None, 0
    while k < len(handler):
        c, step = handler[k], 1
        entity = _QUOTE_ENTITY.match(handler, k)
        if entity:
            c, step = _QUOTES[entity.group(0).lower()], len(entity.group(0))
        if c == HOLE:
            (quoted if quote else bare).append(k)
        elif quote:
            if c == "\\":
                step = 2
            elif c == quote:
                quote = None
        elif c in "'\"`":
            quote = c
        elif handler.startswith("/*", k):
            end = handler.find("*/", k + 2)
            step = (len(handler) if end < 0 else end + 2) - k
        elif handler.startswith("//", k):
            end = handler.find("\n", k)
            step = (len(handler) if end < 0 else end) - k
        k += step
    return quoted, bare, quote is not None


def _handlers_in(text: str):
    """(start, end, whether the literal ends before the attribute does) of the value of
    each event attribute in some HTML."""
    for m in _ON.finditer(text):
        start = m.end()
        quote = text[start:start + 1]
        if quote in ("'", '"') and quote:
            end = text.find(quote, start + 1)
            yield (start + 1, len(text), True) if end < 0 else (start + 1, end, False)
        elif quote:
            end = next((k for k in range(start, len(text)) if text[k] in " \t\r\n>"), len(text))
            yield start, end, end == len(text)


class _Handlers:
    """Every inline handler of one script: what is wrong in it, and how much was read."""

    def __init__(self, name: str, text: str, first_line: int = 1):
        self.src = _Script(name, text, first_line)
        self.hits, self.seen, self.values, self.built = [], 0, 0, set()
        self._named = set()
        for kind, start, _end in self.src.tokens:
            if kind not in ("str", "tpl"):
                continue
            said, at = self.src.written[start]
            for a, b, cut in _handlers_in(said):
                self.seen += 1
                self._read(said[a:b], at[a:b], start, cut)
        for m in _SET_ATTRIBUTE.finditer(text):
            if self.src.is_code[m.start()]:
                self.seen += 1
                self._set_attribute(m)

    def _read(self, handler, at, literal, cut):
        """A handler's text: `at` a source position a character, `literal` the start of
        the literal it is written in, `cut` whether it goes on past that literal."""
        quoted, bare, open_string = _values(handler)
        self.values += len(quoted) + len(bare)
        self.hits += [at[k] for k in quoted]
        if cut and open_string:
            end = self.src.literal_at(literal)[2]
            if self.src.text[self.src.after(end):][:1] == "+":
                self.hits.append(end - 1)
        for k in bare:
            if at[k] in self.src.holes:             # a ${...}, not a Jinja value
                self._handler_text(*self.src.holes[at[k]])

    def _handler_text(self, start, end):
        """The expression text[start:end] gives a handler's text: read the literals it
        can be, and those given to the names it can be."""
        for a, b in self._can_be(start, end):
            token = self.src.literal_at(a)
            if token and token[2] == b:
                said, at = self.src.written[a]
                self._read(said, at, a, True)
            elif _NAME.match(self.src.text, a, b) and self.src.text[a:b] not in self._named:
                self._named.add(self.src.text[a:b])
                self._given_to(self.src.text[a:b])

    def _given_to(self, name):
        for m in re.finditer(r"(?<![\w$.])" + re.escape(name) + r"\s*(?:\+|\?\?|\|\||&&)?=(?![=>])", self.src.text):
            if self.src.is_code[m.start()]:
                start = self.src.after(m.end())
                end = self._until(start, ";,")
                if any(self.src.literal_at(a) for a, _b in self._can_be(start, end)):
                    self.built.add(name)
                self._handler_text(start, end)

    def _until(self, start, stops) -> int:
        """Where the expression that starts here ends: one of `stops` outside every
        bracket, or a bracket that closes one opened before it."""
        depth, i, text = 0, start, self.src.text
        while i < len(text):
            if self.src.is_code[i]:
                if text[i] in "([{":
                    depth += 1
                elif text[i] in ")]}":
                    if depth == 0:
                        return i
                    depth -= 1
                elif depth == 0 and text[i] in stops:
                    return i
            i += 1
        return i

    def _can_be(self, start, end):
        """(start, end) of each piece the expression's value can be or be joined from:
        split at ?:, ||, &&, ?? and + outside every bracket, brackets round a piece
        taken off."""
        text, code, depth, cuts, i = self.src.text, self.src.is_code, 0, [], start
        while i < end:
            if code[i]:
                two = text[i:i + 2]
                if text[i] in "([{":
                    depth += 1
                elif text[i] in ")]}":
                    depth -= 1
                elif depth == 0 and two in ("||", "&&", "??"):
                    cuts.append((i, i + 2))
                    i += 2
                    continue
                elif depth == 0 and two == "?." and not text[i + 2:i + 3].isdigit():
                    i += 2
                    continue
                elif depth == 0 and text[i] in "?:+":
                    cuts.append((i, i + 1))
            i += 1
        pieces, a = [], start
        for x, y in cuts + [(end, end)]:
            lo, hi = self.src.after(a), x
            while hi > lo and text[hi - 1].isspace():
                hi -= 1
            if lo < hi:
                if text[lo] == "(" and self._until(lo + 1, "") == hi - 1:
                    pieces += self._can_be(lo + 1, hi - 1)
                else:
                    pieces.append((lo, hi))
            a = y
        return pieces

    def _set_attribute(self, m):
        start = self.src.after(m.end())
        token = self.src.literal_at(start)
        self.values += 1
        plain = (token and HOLE not in self.src.written[start][0]
                 and self.src.text[self.src.after(token[2])] == ")")
        if not plain:
            self.hits.append(start)

    def report(self) -> list:
        return self.src.report(p for p in self.hits if self.src.line_of(p) not in self.src.excused)


_NOT_MARKUP = re.compile(r"<script\b[^>]*>.*?</script\s*>|<style\b[^>]*>.*?</style\s*>|<!--.*?-->",
                         re.IGNORECASE | re.DOTALL)
_JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.DOTALL)
_JINJA_COMMENT = re.compile(r"\{#.*?#\}", re.DOTALL)
_JS_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.DOTALL)


class _Markup:
    """The inline handlers in a template's own HTML."""

    def __init__(self, name: str, text: str):
        def blank(m):
            hole = m.group(0).startswith("{{")
            return (HOLE if hole else BLANK) + BLANK * (len(m.group(0)) - 1)

        excused = {text.count("\n", 0, text.index(MARKER, m.start()))
                   for m in _JINJA_COMMENT.finditer(text) if _reason(m.group(0))}
        html = _JINJA.sub(blank, text)
        html = _NOT_MARKUP.sub(lambda m: BLANK * len(m.group(0)), html)
        self.seen, self.values, hits = 0, 0, set()
        for a, b, _cut in _handlers_in(html):
            self.seen += 1
            quoted, bare, _open = _values(html[a:b])
            self.values += len(quoted) + len(bare)
            line = html.count("\n", 0, a)
            if line in excused or any(_reason(c) for c in _JS_COMMENT.findall(html[a:b])):
                continue
            hits.update(html.count("\n", 0, a + k) for k in quoted)
        lines = text.split("\n")
        self.hits = [f"{name}:{n + 1}: {lines[n].strip()[:160]}" for n in sorted(hits)]


def quoted_values(name: str, text: str, first_line: int = 1) -> list:
    """Every line of a script holding a value between quotes in an inline handler."""
    return _Handlers(name, text, first_line).report()


def markup_sources():
    for path in sorted(js.TEMPLATES.rglob("*.html")):
        yield path.relative_to(js.HUB).as_posix(), path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# The real tree.
# ---------------------------------------------------------------------------

def test_no_value_sits_between_quotes_in_an_inline_handler():
    hits = [h for name, text, first in frontend_sources() for h in quoted_values(name, text, first)]
    hits += [h for name, text in markup_sources() for h in _Markup(name, text).hits]
    assert not hits, (
        f"{len(hits)} line(s) put a value between quotes in an inline handler, where an apostrophe "
        "in it (O'Brien's Shelf, Robin's Egg Blue) ends the string and the button does nothing, and "
        "other text can run:\n  " + "\n  ".join(hits) + "\n" + FIX)


def test_the_scan_still_reads_the_pages_handlers():
    """A rule that stopped seeing handlers would pass on anything: the page has well over
    these, and each shape is among them."""
    read = {name: _Handlers(name, text, first) for name, text, first in frontend_sources()}
    seen, values = sum(h.seen for h in read.values()), sum(h.values for h in read.values())
    assert seen >= 90 and values >= 75, (
        f"the scan read {seen} inline handlers holding {values} values in the page's scripts: fewer "
        "than the page has, so either many are gone (lower these floors) or the scan lost them")
    markup = sum(_Markup(name, text).seen for name, text in markup_sources())
    assert markup >= 80, f"the scan read {markup} inline handlers in the templates' HTML"
    built = {n for h in read.values() for n in h.built}
    assert {"badgeClick", "handler"} <= built, (
        f"rule 3 reads handler text built in a variable first; it saw only {sorted(built)}")


# ---------------------------------------------------------------------------
# The rules, on made-up source.
# ---------------------------------------------------------------------------

M = "static/js/modules/fake.js"


@pytest.mark.parametrize("line", [
    "el.innerHTML = `<a onclick=\"openManage('${id}')\">x</a>`;",
    "el.innerHTML = `<a onclick=\"f(1); openManage('${row.id || ''}', 2)\">x</a>`;",
    "el.innerHTML = `<a class=\"b\" onmousedown='go(\"${id}\")'>x</a>`;",
    "el.innerHTML = `<a onclick=\"go(&quot;${id}&quot;)\">x</a>`;",
    "el.innerHTML = `<a onclick=\"go(&#39;ID:${id}&#39;)\">x</a>`;",
    "el.innerHTML = `<a onclick=\"go(\\`${id}\\`)\">x</a>`;",
    "el.innerHTML = `<a onclick=go('${id}')>x</a>`;",
    "el.innerHTML = `<a ONCLICK = \"go('${id}')\">x</a>`;",
    "el.innerHTML = `<b>${rows.map((r) => `<a onclick=\"go('${r.id}')\">x</a>`).join('')}</b>`;",
    "el.innerHTML = '<a onclick=\"go(\\'' + id + '\\')\">x</a>';",
    "el.innerHTML = '<a onclick=\"go(\\'' /* the place */ + id + '\\')\">x</a>';",
    "el.innerHTML = `<a onclick=\"go('` + id + `')\">x</a>`;",
    "el.innerHTML = `<a onclick=\"${on ? `go('${id}')` : ''}\">x</a>`;",
    "el.setAttribute('onclick', `go('${id}')`);",
    "el.setAttribute('onclick', `go(${SpoolCardBuilder.jsArg(id)})`);",
    "el.setAttribute(\"onmousedown\", 'go(' + id + ')');",
    "el.setAttribute('onclick', handler);",
    "el.innerHTML = `<a onclick=\"go('${jsArg(id)}')\">x</a>`;",
], ids=["plain", "after-other-code", "single-quoted-attribute", "entity-quotes", "entity-apostrophes",
        "backticks", "bare-attribute", "any-case", "nested-template", "joined", "joined-past-a-comment",
        "joined-templates", "a-literal-in-the-attributes-own-hole", "set-attribute", "set-attribute-jsarg",
        "set-attribute-joined", "set-attribute-name", "jsarg-between-quotes"])
def test_a_value_between_quotes_is_caught(line):
    assert quoted_values(M, f"const a = 1;\n{line}\n") == [f"{M}:2: {line[:160]}"]


@pytest.mark.parametrize("given", [
    "const click = `openManage('${id}')`;",
    "let click = ''; if (id) click = `openManage('${id}')`;",
    "let click = 'a();'; click += `openManage('${id}')`;",
    "let click; click ??= `openManage('${id}')`;",
    "const click = has ? (big ? `a('${id}')` : '') : '';",
    "const click = has && `openManage('${id}')`;",
    "const click = 'openManage(\\'' + id + '\\')';",
    "const inner = `openManage('${id}')`; const click = inner;",
], ids=["const", "a-later-assignment", "added-to", "given-when-empty", "nested-ternary", "and", "joined", "through-another-name"])
@pytest.mark.parametrize("use", ["${click}", "event.stopPropagation(); ${click}", "${off ? '' : click}"])
def test_handler_text_built_first_is_read(given, use):
    """The cards' badgeClick, the Quick-Swap tiles' handler: the text is written on one
    line and put into the attribute on another."""
    text = f"{given}\nel.innerHTML = `<a onclick=\"{use}\">x</a>`;\n"
    assert quoted_values(M, text) == [f"{M}:1: {given}"]


@pytest.mark.parametrize("text", [
    "el.innerHTML = `<a onclick=\"openManage(${SpoolCardBuilder.jsArg(id)})\">x</a>`;",
    "el.innerHTML = `<a onclick=\"openSpool(${item.id}, 'search')\">x</a>`;",
    "el.innerHTML = `<a onclick=\"go('a', ${item.id}, 'b')\">'${id}'</a>`;",
    "el.innerHTML = `<a onclick=\"go('it\\\\'s', ${item.id})\">x</a>`;",
    "el.innerHTML = `<a onclick=\"go(); // it's here\n ${more}\">x</a>`;",
    "el.innerHTML = `<a data-onclick=\"'${id}'\" title=\"a '${id}'\" once=\"'${id}'\">x</a>`;",
    "el.innerHTML = `<a onclick=\"go()\" title=\"it's '${esc(id)}'\">x</a>`;",
    "el.innerHTML = '<a onclick=\"go()\">' + esc(id) + '</a>';",
    "el.innerHTML = `<a onclick=\"${click}\">x</a>`; const click = `openManage(${jsArg(id)})`;",
    "const note = `the place '${id}'`; el.innerHTML = `<a onclick=\"${click}\">x</a>`;",
    "el.innerHTML = `<a onclick=\"${say(click)}\">x</a>`; const click = `'${id}'`;",
    "el.setAttribute('onclick', 'go(\"a\")'); el.setAttribute('title', `'${id}'`);",
    "el.setAttribute('data-onclick', `'${id}'`); // el.setAttribute('onclick', `'${id}'`)",
    "// `<a onclick=\"go('${id}')\">`\n/* onclick=\"go('${id}')\" */ const re = /onclick=\"go\\('/;",
    "el.addEventListener('click', () => go(`'${id}'`));",
], ids=["jsarg", "a-number", "quotes-closed-before-it", "an-escaped-quote", "a-comment-in-the-handler",
        "other-attributes", "a-title-after", "joined-outside", "built-with-jsarg", "a-name-no-handler-uses",
        "a-functions-answer", "set-attribute-plain", "set-attribute-other", "comments", "a-listener"])
def test_other_source_passes(text):
    assert quoted_values(M, text + "\n") == []


@pytest.mark.parametrize("line", [
    "el.innerHTML = `<a onclick=\"go('${key}')\">x</a>`;  // handler-arg-ok: a key of [a-z_] only",
    "el.innerHTML = `<a onclick=\"go('${key /* handler-arg-ok: a key of [a-z_] only */}')\">x</a>`;",
])
def test_a_line_that_says_why_passes(line):
    assert quoted_values(M, line + "\n") == []


@pytest.mark.parametrize("line", [
    "el.innerHTML = `<a onclick=\"go('${key}')\">x</a>`;  // handler-arg-ok:",
    "el.innerHTML = `<a onclick=\"go('${key /* handler-arg-ok: */}')\">x</a>`;",
    "el.innerHTML = `<a title=\"handler-arg-ok: no comment\" onclick=\"go('${key}')\">x</a>`;",
])
def test_a_marker_with_no_reason_or_outside_a_comment_does_not_count(line):
    assert quoted_values(M, line + "\n") == [f"{M}:1: {line[:160]}"]


def test_a_handler_in_a_long_template_reports_the_values_own_line():
    text = "el.innerHTML = `\n  <a class=\"b\"\n     onclick=\"go(1,\n       '${id}')\">x</a>`;\n"
    assert quoted_values(M, text) == [f"{M}:4: '${{id}}')\">x</a>`;"]


T = "templates/x.html"


@pytest.mark.parametrize("html", [
    "<a onclick=\"go('{{ place }}')\">x</a>",
    "<a onclick='go(\"{{ place }}\")'>x</a>",
    "<a onclick=\"go('{{ url_for(\"page\", id=place) }}')\">x</a>",
    "<a onclick=\"{% if a %}go('ID:{{ place }}'){% endif %}\">x</a>",
], ids=["double", "single", "quotes-in-the-jinja", "in-a-condition"])
def test_a_jinja_value_between_quotes_in_a_templates_handler_is_caught(html):
    assert _Markup(T, f"<div>\n{html}\n</div>").hits == [f"{T}:2: {html}"]


@pytest.mark.parametrize("html", [
    "<a onclick=\"go({{ count }}, 'x')\" title=\"'{{ place }}'\">x</a>",
    "<!-- <a onclick=\"go('{{ place }}')\"> -->",
    "<script>el.innerHTML = '';</script><style>a[onclick=\"go('{{ place }}')\"] {}</style>",
    "<a onclick=\"go('{{ kind }}') // handler-arg-ok: one of two words\">x</a>",
    "<a onclick=\"go('{{ kind }}')\">x</a> {# handler-arg-ok: one of two words #}",
    "{# handler-arg-ok: #} <a onclick=\"go('{{ kind }}')\">x</a> {# handler-arg-ok: one of two words #}",
], ids=["a-number", "a-comment", "not-markup", "said-in-the-handler", "said-in-a-jinja-comment",
        "said-in-the-second-comment"])
def test_other_markup_passes(html):
    assert _Markup(T, html).hits == []


@pytest.mark.parametrize("html", [
    "<a onclick=\"go('{{ kind }}') // handler-arg-ok:\">x</a>",
    "<a onclick=\"/* handler-arg-ok: */ go('{{ kind }}')\">x</a>",
    "<a onclick=\"go('{{ kind }}')\">x</a> {# handler-arg-ok: #}",
])
def test_a_markup_marker_with_no_reason_does_not_count(html):
    assert _Markup(T, html).hits == [f"{T}:1: {html}"]


def test_a_jinja_value_in_an_inline_scripts_handler_is_caught():
    line = "el.innerHTML = '<a onclick=\"go(\\'{{ place }}\\')\">x</a>';"
    assert quoted_values(T, f"\n{line}\n", first_line=30) == [f"{T}:31: {line}"]
    # The same text in a module is no Jinja: nothing fills it in.
    assert quoted_values(M, line + "\n") == []
