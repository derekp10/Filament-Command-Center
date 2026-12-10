"""Group 68.10 (Derek, 2026-12-08, Call 3 (a)): every library FCC's pages load from a CDN is pinned
to one exact version.

SweetAlert2 was loaded as `sweetalert2@11`, "the newest 11.x": a new release could change how
Force Location's box or the other Swal prompts handle Escape or Tab one morning, with no change in
FCC, and the tests that passed the day before had run against the older copy. Pinned, an update is
a deliberate step with its own test run (the load-order canary's CDN_GLOBALS is read again from the
new bundle then). Bootstrap, Bootstrap Icons and qrcodejs were pinned already.

What it reads (Group 68's review, F4: it saw only a quoted https:// src or href on a <script> or
<link> tag): in the templates, a <script> or <link> tag's src or href, quoted or not, written as
https://, http:// or // (protocol-relative); an import in an inline <script> (`import ... from`,
`import(...)`, `importScripts(...)`); and an @import or url() in a <style> block or a style
attribute; in static/js and static/css, the same imports, @imports and url()s, and a script's src
set to an outside address. A tag is read as the HTML tokenizer reads one: a quote opens a value
only after its '=', and a '>' inside a quoted value doesn't end the tag (the check of the review's
fixes, K7: `<link media="(width > 600px)" href=...>` ended at the media query's '>', and its
address went unread); and in JavaScript an address may be in quotes or in a backtick literal with
no ${...} (K7). In a page's JavaScript every string that is wholly an address on a library CDN
(_LIBRARY_HOSTS: the CDNs below and jsDelivr's mirrors, unpkg, esm.sh and their kin), or wholly an
outside address whose path is a script or a stylesheet (.js, .mjs, .css) or names a version (`@1`),
on any host, is judged too, wherever it stands: kept in a name before it is loaded, set as a
stylesheet's href, or handed to a call this reader doesn't know (the end check of Group 68, B4:
each went unread); so is the JavaScript of a template's inline handler (onclick, onload), and an
address's scheme and host are read in any case (the check of the end check's fixes, M5: a
mirror's, another host's, a handler's and a capital scheme's went unread). A script's or link's
src or href that Jinja writes is FCC's own only when it is wholly one url_for(...) (of any route)
with a plain tail at most; any other is read as an address this test can't read a version in
(B4; M5: one that only started with url_for('static', ...) passed; M6: url_for of FCC's own route
read red), so it fails until it is written out. Each outside address is read for its version
where the CDN puts it (jsDelivr's npm/<package>@<version>/ and gh/<user>/<repo>@<version>/, cdnjs's
ajax/libs/<name>/<version>/), so a /1.2.3/ folder further on is no version (it passed
`sweetalert2@11/dist/1.2.3/x.js`), and an address on a CDN this test can't read fails as such.

What it can't see: an address built from pieces in JavaScript (a backtick literal holding ${...}
among them) or inside a longer string, an address Jinja writes into a JavaScript string
(`const LIB = '{{ lib_url }}'`), a library on a site of its own whose address is neither a script
or stylesheet's path nor a versioned one, loaded by JavaScript other than by an import or a src
(a stylesheet's href set to it, a fetch, a worker), a library a page writes into the DOM as HTML,
and a character reference in a tag's value (`&amp;`), read as written. It over-counts: such an
address (on a library CDN, or a script's, stylesheet's or versioned path on any host) in quotes
anywhere in JavaScript that loads nothing (a comment, a link a person follows, a URL's base) is
judged as a load (write it pinned, or without its quotes; M6).

Offline: reads the templates and static files, sends nothing.
"""
import os
import re

import pytest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TEMPLATES = os.path.join(HUB, "templates")
STATIC = os.path.join(HUB, "static")

# A scheme in any case: a browser reads HTTPS: as https: (the check of the end check's fixes, M5).
_ADDRESS = r"(?:(?i:https?):)?//[^\s\"'`<>()]+"
# A JavaScript string holding an address: in quotes, or a backtick literal with no ${...} (the
# check of the review's fixes, K7). The address is the first group that matched.
_JS_LITERAL = r"""(?:["'](""" + _ADDRESS + r""")["']|`(?![^`]*\$\{)(""" + _ADDRESS + r""")`)"""
# An import in JavaScript: `import x from "…"`, `import "…"`, `import("…")`, `importScripts("…")`.
_JS_IMPORT = re.compile(r"""\bimport(?:Scripts)?\s*(?:\(\s*|[^;'"`()]*?\bfrom\s*|)""" + _JS_LITERAL)
# A script's src set in JavaScript: `.src = "…"` or `setAttribute("src", "…")`.
_JS_SRC = re.compile(r"""(?:\.src\s*=\s*|setAttribute\(\s*["'`]src["'`]\s*,\s*)""" + _JS_LITERAL)
# CSS: `@import "…"`, `@import url(…)`, `url(…)`.
_CSS = re.compile(r"""(?:@import\s+(?:url\(\s*)?|url\(\s*)["']?(""" + _ADDRESS + r""")""", re.IGNORECASE)
# The start of a <script>, <link> or <style> tag; its attributes are read by _tag_attributes.
_TAG_START = re.compile(r"<(script|link|style)(?=[\s/>])", re.IGNORECASE)
_STYLE_ATTR = re.compile(r"""\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
# An inline handler (onclick, onload, ...): its value is the page's JavaScript (M5).
_HANDLER_ATTR = re.compile(r"""\son[a-z]+\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
# Hosts that serve libraries: a JavaScript string that is wholly an address on one is judged
# wherever it stands (the end check of Group 68, B4). One not in _CDNS fails as a CDN this test
# can't read.
_LIBRARY_HOSTS = re.compile(
    r"^(?:https?:)?//(?:(?:[\w-]+\.)*jsdelivr\.net|cdnjs\.cloudflare\.com|unpkg\.com|(?:cdn\.)?esm\.sh|"
    r"cdn\.skypack\.dev|ga\.jspm\.io|ajax\.googleapis\.com|code\.jquery\.com|"
    r"(?:stackpath|maxcdn|netdna)\.bootstrapcdn\.com|cdn\.tailwindcss\.com|fonts\.googleapis\.com|"
    r"fonts\.gstatic\.com|(?:kit|use)\.fontawesome\.com|cdn\.datatables\.net)(?:[/:?#]|$)", re.IGNORECASE)
# An outside address whose path is a script or a stylesheet, or names a version, on any host: a
# library wherever it is kept (the check of the end check's fixes, M5).
_LIBRARY_PATH = re.compile(r"^(?:https?:)?//[^/?#]+/[^?#]*?(?:\.(?:m?js|css)(?:[?#]|$)|@\d)", re.IGNORECASE)
_JS_STRING = re.compile(_JS_LITERAL)
# A src or href Jinja writes on FCC's own server: wholly one url_for (of any endpoint), with a plain
# tail at most (B4; M5: one that only started with url_for('static', ...) and wrote more passed;
# M6: url_for of another route read red).
_JINJA_OWN = re.compile(r"""^\{\{\s*url_for\(\s*['"][\w.]+['"]\s*(?:,[^{}%]*)?\)\s*\}\}[^{}%]*$""")

# Where each CDN keeps the version in its addresses.
_CDNS = (
    ("jsDelivr npm", re.compile(r"^https?://(?:[\w-]+\.)*jsdelivr\.net/npm/(?:@[^/@]+/)?[^/@]+@(?P<v>[^/]+)(?:/|$)")),
    ("jsDelivr gh", re.compile(r"^https?://(?:[\w-]+\.)*jsdelivr\.net/gh/[^/@]+/[^/@]+@(?P<v>[^/]+)(?:/|$)")),
    ("cdnjs", re.compile(r"^https?://cdnjs\.cloudflare\.com/ajax/libs/[^/]+/(?P<v>[^/]+)/")),
)
_EXACT = re.compile(r"^v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.]+)?$")


def _line(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def _outside(url: str) -> bool:
    return bool(re.match(r"^(?:https?:)?//", url.strip(), re.IGNORECASE))


def _tag_attributes(text: str, i: int):
    """(end, [(name, value), ...]) of the start tag whose name ends at `i`, read as the HTML
    tokenizer reads its attributes: a quote opens a value only after the attribute's '=', a '>'
    inside a quoted value doesn't end the tag, and an unquoted value runs to a space or a '>'. None
    when the tag never ends (the check of the review's fixes, K7)."""
    attrs, n = [], len(text)
    while i < n:
        while i < n and (text[i].isspace() or text[i] == "/"):
            i += 1
        if i >= n:
            return None
        if text[i] == ">":
            return i + 1, attrs
        j = i + 1                       # an '=' first is part of the name
        while j < n and not text[j].isspace() and text[j] not in "/>=":
            j += 1
        name, i = text[i:j].lower(), j
        while i < n and text[i].isspace():
            i += 1
        value = ""
        if i < n and text[i] == "=":
            i += 1
            while i < n and text[i].isspace():
                i += 1
            if i < n and text[i] in "\"'":
                close = text.find(text[i], i + 1)
                if close < 0:
                    return None
                value, i = text[i + 1:close], close + 1
            else:
                j = i
                while j < n and not text[j].isspace() and text[j] != ">":
                    j += 1
                value, i = text[i:j], j
        attrs.append((name, value))
    return None


def _start_tags(text: str):
    """(offset, tag name, attributes, end) of each <script>, <link> and <style> start tag."""
    for m in _TAG_START.finditer(text):
        read = _tag_attributes(text, m.end())
        if read is not None:
            yield m.start(), m.group(1).lower(), read[1], read[0]


def _bodies(text: str, tag: str):
    """(offset, text) of each <tag> element's body: from its start tag's end to its end tag."""
    end_tag = re.compile(r"</" + tag + r"\s*>", re.IGNORECASE)
    for _at, name, _attrs, end in _start_tags(text):
        if name == tag:
            close = end_tag.search(text, end)
            if close:
                yield end, text[end:close.start()]


def _js_urls(js: str):
    """(offset, address) of each import or script src in a piece of JavaScript, then of every other
    string that is wholly an address on a library CDN (B4), each string read once."""
    seen = set()
    for rx in (_JS_IMPORT, _JS_SRC, _JS_STRING):
        for m in rx.finditer(js):
            group = next(i for i in range(1, len(m.groups()) + 1) if m.group(i) is not None)
            url = m.group(group)
            if m.start(group) in seen or (rx is _JS_STRING and not (_LIBRARY_HOSTS.match(url)
                                                                     or _LIBRARY_PATH.match(url))):
                continue
            seen.add(m.start(group))
            yield m.start(), url


def _template_urls(text: str):
    """(offset, address) of each outside address a template loads."""
    for at, name, attrs, _end in _start_tags(text):
        if name in ("script", "link"):
            for attr, url in attrs:
                if attr not in ("src", "href"):
                    continue
                url = url.strip()
                if _outside(url) or (("{{" in url or "{%" in url) and not _JINJA_OWN.match(url)):
                    yield at, url
    scripts = list(_bodies(text, "script"))
    for m in _HANDLER_ATTR.finditer(text):
        g = 1 if m.group(1) is not None else 2
        scripts.append((m.start(g), m.group(g)))
    for start, js in scripts:
        for at, url in _js_urls(js):
            yield start + at, url
    styles = list(_bodies(text, "style"))
    for m in _STYLE_ATTR.finditer(text):
        g = 1 if m.group(1) is not None else 2
        styles.append((m.start(g), m.group(g)))
    for start, css in styles:
        for m in _CSS.finditer(css):
            yield start + m.start(), m.group(1)


def _static_urls(name: str, text: str):
    """(offset, address) of each outside address a static file loads."""
    if name.endswith(".css"):
        for m in _CSS.finditer(text):
            yield m.start(), m.group(1)
    else:
        yield from _js_urls(text)


def _outside_urls():
    """(file, line, address) for each outside address the pages load."""
    found = []
    for root, reader, ext in ((TEMPLATES, _template_urls, (".html",)),
                              (STATIC, _static_urls, (".js", ".css"))):
        for folder, _dirs, files in os.walk(root):
            for name in sorted(files):
                if not name.endswith(ext):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
                urls = reader(text) if reader is _template_urls else reader(name, text)
                for at, url in urls:
                    found.append((os.path.relpath(path, HUB).replace("\\", "/"), _line(text, at), url))
    return found


def _version(url: str):
    """(CDN, version) of an outside address, or None for a CDN this test can't read. Its scheme and
    host are read in lower case, as a browser reads them (M5)."""
    m = re.match(r"^(?:(https?):)?//([^/?#]*)(.*)$", url.strip(), re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    full = (m.group(1) or "https").lower() + "://" + m.group(2).lower() + m.group(3)
    for cdn, rx in _CDNS:
        m = rx.match(full)
        if m:
            return cdn, m.group("v")
    return None


def test_the_templates_load_outside_libraries():
    """The check below reads something: today the dashboard loads five outside files."""
    urls = [url for _path, _line, url in _outside_urls()]
    assert len(urls) >= 5, f"Only {len(urls)} outside files found (the reader broke?): {urls}"
    assert any("sweetalert2" in url for url in urls), f"No SweetAlert2 among {urls}"


def test_every_outside_library_is_pinned_to_an_exact_version():
    found = _outside_urls()
    unread = [f"{path}:{line}: {url}" for path, line, url in found if _version(url) is None]
    assert not unread, (
        "These pages load from an address this test can't read a version in (another CDN, or a site "
        "of its own): teach _CDNS where that CDN keeps the version, or load it from one it knows (an "
        "address Jinja writes from a value: write it out in the template):\n  "
        + "\n  ".join(unread))
    loose = [f"{path}:{line}: {url} ({_version(url)[0]}: '{_version(url)[1]}')"
             for path, line, url in found if not _EXACT.match(_version(url)[1])]
    assert not loose, (
        "These pages load a library from a CDN without an exact version, so a new release reaches "
        "FCC unasked: pin each one to the version (and file) it serves now, and read its globals "
        "again in tests/test_load_order_canary_js.py's CDN_GLOBALS:\n  " + "\n  ".join(loose))


def test_sweetalert2_is_the_file_its_old_url_served():
    """The pin names the file `sweetalert2@11` served (jsDelivr's entry for the package), so the
    page loads exactly the bytes it loaded before the pin."""
    swal = [url for _path, _line, url in _outside_urls() if "sweetalert2" in url]
    assert len(swal) == 1, f"SweetAlert2 should load once, from one address: {swal}"
    assert re.fullmatch(r"https://cdn\.jsdelivr\.net/npm/sweetalert2@\d+\.\d+\.\d+/dist/sweetalert2\.all\.min\.js",
                        swal[0]), f"SweetAlert2's address isn't its pinned entry file: {swal[0]}"


def test_the_reader_sees_each_way_a_page_loads_a_library():
    """On made-up pages: every way of loading (a protocol-relative or unquoted src, a <link> in //
    form, an inline module import, a CSS @import and url(), a script's src set in JavaScript) is
    read, and each is judged by the version where its CDN keeps it (Group 68's review, F4)."""
    page = """
<script src="//cdn.jsdelivr.net/npm/sweetalert2@11"></script>
<script src=https://cdn.jsdelivr.net/npm/dayjs@1.11.0/dayjs.min.js></script>
<link rel="stylesheet" href="//cdn.jsdelivr.net/npm/bootstrap-icons@1/font/x.css">
<script type="module">import Swal from "https://cdn.jsdelivr.net/npm/sweetalert2@11/+esm";</script>
<style>@import url("https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.5/font/x.css");
  .x { background: url(https://cdnjs.cloudflare.com/ajax/libs/foo/2.0/x.png); }</style>
<div style="background: url('//cdn.example.com/x.png')"></div>
<input placeholder="https://..." type="url">
<a href="https://prusament.com/">a link, not a load</a>
"""
    got = [url for _at, url in _template_urls(page)]
    assert got == ["//cdn.jsdelivr.net/npm/sweetalert2@11",
                   "https://cdn.jsdelivr.net/npm/dayjs@1.11.0/dayjs.min.js",
                   "//cdn.jsdelivr.net/npm/bootstrap-icons@1/font/x.css",
                   "https://cdn.jsdelivr.net/npm/sweetalert2@11/+esm",
                   "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.5/font/x.css",
                   "https://cdnjs.cloudflare.com/ajax/libs/foo/2.0/x.png",
                   "//cdn.example.com/x.png"], f"The reader saw: {got}"
    js = ("const s = document.createElement('script'); s.src = 'https://cdn.jsdelivr.net/npm/a@1/a.js';\n"
          "import('https://cdn.jsdelivr.net/npm/b@2.0.0/b.js');\n"
          "const link = `https://prusament.com/spool/${pid}/`;  // a string, not a load\n")
    assert [url for _at, url in _static_urls("x.js", js)] == [
        "https://cdn.jsdelivr.net/npm/b@2.0.0/b.js", "https://cdn.jsdelivr.net/npm/a@1/a.js"], (
        f"The static reader saw: {list(_static_urls('x.js', js))}")
    exact = {url: bool(_version(url) and _EXACT.match(_version(url)[1])) for url in (
        "https://cdn.jsdelivr.net/npm/sweetalert2@11.26.26/dist/sweetalert2.all.min.js",
        "https://cdn.jsdelivr.net/npm/sweetalert2@11/dist/1.2.3/x.js",
        "https://cdn.jsdelivr.net/npm/sweetalert2@latest",
        "https://cdn.jsdelivr.net/npm/@scope/pkg@1.2.3/x.js",
        "https://cdn.jsdelivr.net/gh/user/repo@v1.2.3/x.js",
        "https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js",
        "https://cdnjs.cloudflare.com/ajax/libs/foo/2.0/x.png",
        "//cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css")}
    assert exact == {
        "https://cdn.jsdelivr.net/npm/sweetalert2@11.26.26/dist/sweetalert2.all.min.js": True,
        "https://cdn.jsdelivr.net/npm/sweetalert2@11/dist/1.2.3/x.js": False,
        "https://cdn.jsdelivr.net/npm/sweetalert2@latest": False,
        "https://cdn.jsdelivr.net/npm/@scope/pkg@1.2.3/x.js": True,
        "https://cdn.jsdelivr.net/gh/user/repo@v1.2.3/x.js": True,
        "https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js": True,
        "https://cdnjs.cloudflare.com/ajax/libs/foo/2.0/x.png": False,
        "//cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css": True}, f"Judged: {exact}"
    assert _version("//cdn.example.com/x.png") is None, "An unknown CDN is read as one"


FOO = "https://cdn.jsdelivr.net/npm/foo@1/x.js"


@pytest.mark.parametrize("where,text,want", [
    ("template", '<link rel="stylesheet" media="(width > 600px)" href="https://cdn.jsdelivr.net/npm/foo@1/x.css">',
     ["https://cdn.jsdelivr.net/npm/foo@1/x.css"]),
    ("template", f'<script data-x="a>b" src="{FOO}"></script>', [FOO]),
    ("template", f"<script data-x='a>b' src={FOO}></script>", [FOO]),
    ("template", f"<script>import(`{FOO}`);</script>", [FOO]),
    ("template", f"<script>s.src = `{FOO}`;</script>", [FOO]),
    ("static", f"import(`{FOO}`);", [FOO]),
    ("static", f"s.src = `{FOO}`;", [FOO]),
    ("static", f"s.setAttribute(`src`, `{FOO}`);", [FOO]),
    ("template", f'<script data-note="src={FOO}"></script>', []),
    ("template", f'<script data-x="a>b">import("{FOO}");</script>', [FOO]),
    ("static", "import(`https://cdn.jsdelivr.net/npm/foo@${v}/x.js`);", []),
    ("template", "<script>s.src = `https://cdn.jsdelivr.net/npm/foo@${v}/x.js`;</script>", []),
    ("template", f"<script data-x=a'b src={FOO}></script>", [FOO]),
], ids=["a-quoted-gt-before-href", "a-quoted-gt-before-src", "a-single-quoted-gt-then-an-unquoted-src",
        "a-backtick-import-inline", "a-backtick-src-inline", "a-backtick-import-in-js",
        "a-backtick-src-in-js", "a-backtick-setattribute-in-js", "src-written-inside-another-value",
        "a-body-after-a-quoted-gt", "a-backtick-import-built-from-pieces",
        "a-backtick-src-built-from-pieces", "a-quote-inside-an-unquoted-value"])
def test_a_tag_and_a_literal_are_read_as_the_browser_reads_them(where, text, want):
    """The check of Group 68's review fixes (K7): the tag reader ended a tag at its first '>', a
    quoted one too, and the JavaScript reader took an address only in quotes, so an unpinned
    library loaded through any of these passed unseen, not even as an unknown CDN. A src written
    inside another attribute's value is no src; a script's body after a quoted '>' is still read;
    a backtick literal holding ${...} is built from pieces (not seen, as the docstring says); and
    a quote inside an unquoted value opens nothing. RED on d8f91436: the first eight read
    nothing, and the ninth reads the src written inside another value."""
    got = [url for _at, url in (_template_urls(text) if where == "template" else _static_urls("x.js", text))]
    assert got == want, f"Read {got} from {text!r}"


@pytest.mark.parametrize("where,text,want", [
    ("static", "const LIB = 'https://cdn.jsdelivr.net/npm/foo@1/x.js';\n"
               "const s = document.createElement('script'); s.src = LIB;\n",
     ["https://cdn.jsdelivr.net/npm/foo@1/x.js"]),
    ("static", 'link.href = "https://cdn.jsdelivr.net/npm/foo@1/x.css";',
     ["https://cdn.jsdelivr.net/npm/foo@1/x.css"]),
    ("static", "loadScript(`https://unpkg.com/foo@1/x.js`);", ["https://unpkg.com/foo@1/x.js"]),
    ("template", "<script>const LIB = '//cdn.jsdelivr.net/npm/foo@1/x.js'; import(LIB);</script>",
     ["//cdn.jsdelivr.net/npm/foo@1/x.js"]),
    ("static", "import('https://cdn.jsdelivr.net/npm/b@2.0.0/b.js');",
     ["https://cdn.jsdelivr.net/npm/b@2.0.0/b.js"]),
    ("template", '<script src="{{ cdn_base }}/foo.js"></script>', ["{{ cdn_base }}/foo.js"]),
    ("template", "<link rel=\"stylesheet\" href=\"{% if x %}//a.example/x.css{% endif %}\">",
     ["{% if x %}//a.example/x.css{% endif %}"]),
    ("template", "<script src=\"{{ url_for('static', filename='js/x.js') }}?v=2\"></script>", []),
    ("static", "a.href = 'https://prusament.com/';", []),
    ("static", "const tip = 'see https://cdn.jsdelivr.net/npm/foo@1 for more';", []),
], ids=["kept-in-a-name-first", "a-stylesheets-href-set-in-js", "handed-to-a-call-it-doesnt-know",
        "kept-in-a-name-inline", "an-import-read-once", "a-src-jinja-writes",
        "an-href-jinja-writes-in-an-if", "jinjas-own-static-file", "a-link-to-a-site-not-a-cdn",
        "an-address-inside-a-longer-string"])
def test_an_address_on_a_library_cdn_is_judged_wherever_it_stands(where, text, want):
    """The end check of Group 68 (B4): an address kept in a name before it was loaded, a
    stylesheet's href set in JavaScript and an address handed to a call the reader doesn't know
    went unread, and so did a src Jinja writes. In a page's JavaScript every string that is wholly
    an address on a library CDN is now judged, wherever it stands (read once, an import's too); a
    link to another site isn't one, and an address inside a longer string stays unseen, as the
    docstring says. A src or href Jinja writes from anything but url_for('static', ...) is read as
    an address the test can't read a version in. RED on e4e4d5c9: the first four and the two Jinja
    cases read nothing."""
    got = [url for _at, url in (_template_urls(text) if where == "template" else _static_urls("x.js", text))]
    assert got == want, f"Read {got} from {text!r}"


@pytest.mark.parametrize("where,text,want", [
    ("static", "link.href = 'https://gcore.jsdelivr.net/npm/foo@1/x.css';",
     ["https://gcore.jsdelivr.net/npm/foo@1/x.css"]),
    ("static", "const LIB = 'https://fastly.jsdelivr.net/npm/foo@1/x.js'; s.src = LIB;",
     ["https://fastly.jsdelivr.net/npm/foo@1/x.js"]),
    ("static", "const LIB = 'https://cdn.esm.sh/foo@1'; load(LIB);", ["https://cdn.esm.sh/foo@1"]),
    ("static", "s.src = 'HTTPS://cdn.jsdelivr.net/npm/foo@1/x.js';", ["HTTPS://cdn.jsdelivr.net/npm/foo@1/x.js"]),
    ("template", "<button onclick=\"loadLib('https://cdn.jsdelivr.net/npm/foo@1/x.js')\">x</button>",
     ["https://cdn.jsdelivr.net/npm/foo@1/x.js"]),
    ("static", "const LIB = 'https://libs.example.test/foo/x.min.js'; load(LIB);",
     ["https://libs.example.test/foo/x.min.js"]),
    ("template", "<script src=\"{{ url_for('static', filename='x.js') if local else cdn_url }}\"></script>",
     ["{{ url_for('static', filename='x.js') if local else cdn_url }}"]),
    ("template", "<script src=\"{{ url_for('static', filename='') }}{{ lib }}\"></script>",
     ["{{ url_for('static', filename='') }}{{ lib }}"]),
    ("template", "<link rel=\"manifest\" href=\"{{ url_for('manifest') }}\">", []),
    ("static", "a.href = 'https://docs.example.test/guide/page';", []),
], ids=["a-jsdelivr-mirror-href", "a-jsdelivr-mirror-kept-in-a-name", "esm-shs-cdn-host", "a-capital-scheme",
        "an-inline-handler", "a-script-file-on-a-host-it-doesnt-name", "jinja-static-then-more-in-one-value",
        "jinja-static-then-another-value", "url_for-of-fccs-own-route", "a-link-to-a-page"])
def test_an_address_is_read_in_any_case_on_any_library_host_and_in_a_handler(where, text, want):
    """The check of the end check's fixes (M5, M6): the reader knew 14 library hosts, in lower
    case, in <script> bodies, so a library on jsDelivr's own mirrors or on a host it didn't name, a
    scheme in capitals and an inline handler's JavaScript went unread; a Jinja src that only
    started with url_for('static', ...) passed; and url_for of FCC's own route read red. RED on
    18bd191c: all but the last."""
    got = [url for _at, url in (_template_urls(text) if where == "template" else _static_urls("x.js", text))]
    assert got == want, f"Read {got} from {text!r}"


def test_a_version_is_read_in_any_case_and_on_jsdelivrs_mirrors():
    """M5: a scheme or host in capitals, which a browser reads as written in lower case, and
    jsDelivr's mirrors, which serve its npm/ and gh/ paths, are read for their version."""
    assert _version("HTTPS://CDN.JSDELIVR.NET/npm/foo@1.2.3/x.js") == ("jsDelivr npm", "1.2.3")
    assert _version("https://fastly.jsdelivr.net/npm/foo@1.2.3/x.js") == ("jsDelivr npm", "1.2.3")
    assert _version("//Gcore.jsDelivr.net/gh/u/r@v1.2.3/x.js") == ("jsDelivr gh", "v1.2.3")
    assert _version("https://libs.example.test/foo/x.min.js") is None
