"""Group 68.7: no browser test writes dev's shared scan buffer unless it says so.

The dashboard saves its whole scan buffer to the server (/api/state/buffer) on
any render the server didn't cause, and the server's buffer is shared: every
page loads it, and a blind slot-label scan loads its first spool. Browser tests
that put a spool in the page's buffer, or emptied it, wrote dev's (found
2026-11-15, Group 45's write-up). conftest's `context` fixture now answers
/api/state/buffer in the browser, from a buffer of the test's own, before any
page exists, unless the test carries `@pytest.mark.shared_buffer`.

Offline: every route a test registers that could catch the buffer's URL passes
a request on with `route.fallback()`, which reaches the context's buffer, never
with `route.continue_()` or `route.fetch()`, which send it to dev past it; and
`with_held_spool` is gone. With the container: the context answers the page's
buffer (a save never reaches dev), also under a later page catch-all that
passes requests on; a harness that answers the buffer on the context itself
still gets the page's saves; and a test marked `shared_buffer` reaches dev's
buffer and leaves it as it found it.

What the source check can't see: a route registered through a helper in
another module whose pattern or handler it can't read here (a pattern built in
another function, a handler imported from elsewhere: each is reported, not
passed), a request sent with `page.request` or Python's `requests`, and the
server's own buffer (state.GLOBAL_BUFFER), which a test that posts a slot scan
to dev's FCC still reads.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
import requests

import conftest

TESTS = Path(__file__).resolve().parent
BUFFER_URL = "http://localhost:8000/api/state/buffer"
PASSES_ON = ("continue_", "fetch")


# --- offline: the source check -------------------------------------------------------------

def _glob_rx(glob: str) -> str:
    """Playwright's URL glob as a regex: ** any characters, * any but '/', {a,b} either."""
    out, i = [], 0
    while i < len(glob):
        if glob.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        c = glob[i]
        if c == "*":
            out.append("[^/]*")
        elif c == "{" and "}" in glob[i:]:
            j = glob.index("}", i)
            out.append("(?:" + "|".join(re.escape(p) for p in glob[i + 1:j].split(",")) + ")")
            i = j + 1
            continue
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


def _strings_of(node, consts):
    """The text of a string expression with each part it can't read as '**', or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "**" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _strings_of(node.left, consts), _strings_of(node.right, consts)
        if left is None and right is None:
            return None
        return (left if left is not None else "**") + (right if right is not None else "**")
    if isinstance(node, ast.Name) and node.id in consts:
        return consts[node.id]
    return None


def _may_catch_buffer(pattern, consts) -> bool:
    """Whether a route's URL pattern could match the buffer's URL. A pattern it
    can't read counts as one that could."""
    text = _strings_of(pattern, consts)
    if text is not None:
        return re.fullmatch(_glob_rx(text), BUFFER_URL) is not None
    if (isinstance(pattern, ast.Call) and isinstance(pattern.func, ast.Attribute)
            and pattern.func.attr == "compile" and pattern.args):
        rx = _strings_of(pattern.args[0], consts)
        if rx is not None and "**" not in rx:
            return re.search(rx, BUFFER_URL) is not None
        return True
    if isinstance(pattern, ast.Lambda) and isinstance(pattern.body, ast.Compare):
        cmp = pattern.body
        arg = pattern.args.args[0].arg if pattern.args.args else None
        if (len(cmp.ops) == 1 and isinstance(cmp.ops[0], ast.In) and isinstance(cmp.comparators[0], ast.Name)
                and cmp.comparators[0].id == arg):
            text = _strings_of(cmp.left, consts)
            if text is not None:
                return all(part in BUFFER_URL for part in text.split("**") if part)
    return True


def _module_strings(tree) -> dict:
    """Names assigned one string literal (any scope) and never anything else."""
    seen: dict = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    v = n.value.value if isinstance(n.value, ast.Constant) and isinstance(n.value.value, str) else None
                    seen.setdefault(t.id, set()).add(v)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1 and None not in v}


def _passes_on(node) -> set:
    return {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute) and n.attr in PASSES_ON}


def _route_sites():
    """(file, line, pattern text, handler text, what it calls) for every route that
    could catch the buffer's URL; `what` is None when the handler can't be read."""
    sites = []
    for path in sorted(TESTS.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        consts = _module_strings(tree)
        defs: dict = {}
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.setdefault(n.name, []).append(n)
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "route"):
                continue
            args = list(n.args) + [k.value for k in n.keywords if k.arg in ("url", "handler")]
            if len(args) < 2:
                continue    # a Flask app.route decorator, not a browser route
            pattern, handler = args[0], args[1]
            if not _may_catch_buffer(pattern, consts):
                continue
            if isinstance(handler, ast.Lambda):
                what = _passes_on(handler)
            elif isinstance(handler, (ast.Name, ast.Attribute)):
                name = handler.id if isinstance(handler, ast.Name) else handler.attr
                found = defs.get(name)
                what = set().union(*(_passes_on(d) for d in found)) if found else None
            elif isinstance(handler, ast.Call):
                what = _passes_on(handler)
                if isinstance(handler.func, ast.Name) and handler.func.id in defs:
                    what |= set().union(*(_passes_on(d) for d in defs[handler.func.id]))
            else:
                what = None
            sites.append((path.relative_to(TESTS).as_posix(), n.lineno, ast.unparse(pattern),
                          ast.unparse(handler)[:60], what))
    return sites


def test_no_route_that_could_catch_the_buffer_sends_a_request_past_it():
    """A handler that passes a request on with route.continue_() (or fetches it
    with route.fetch()) sends it to the network past every route not yet asked,
    the context's own buffer among them, so a buffer save reached dev's shared
    buffer. route.fallback() asks those routes first, then the network, as
    before. Every route a test registers whose pattern could match
    /api/state/buffer is held to that; a pattern or handler this check can't
    read counts as one that could."""
    sites = _route_sites()
    assert len(sites) >= 30, f"the check reads too few routes ({len(sites)}): its reading broke"
    bad = [f"{f}:{line}  .route({pat}, {h}) calls {', '.join(sorted(what))}()"
           for f, line, pat, h, what in sites if what]
    unread = [f"{f}:{line}  .route({pat}, {h})" for f, line, pat, h, what in sites if what is None]
    assert not bad, (
        "These route handlers could see the page's /api/state/buffer and pass a request "
        "on to the network past the browser context's own buffer, so a buffer save "
        "would reach dev's shared one. Pass it on with route.fallback() instead (it asks "
        "the routes registered before this one, then the network), or answer it:\n  "
        + "\n  ".join(bad))
    assert not unread, (
        "This check can't read these routes' handlers, so it can't tell whether they pass "
        "a request to dev past the page's own buffer. Define the handler in the same "
        "file, or teach the check:\n  " + "\n  ".join(unread))


def test_the_check_reads_what_it_must():
    """The source check's reading, on made-up sources: a catch-all glob, an api
    glob and the buffer's own path could catch the buffer; another path, a regex
    for another path and a predicate testing for another path can't; a pattern
    it can't read could."""
    tree = ast.parse("""
page.route("**/*", a)
page.route("**/api/**", b)
page.route("**/api/state/buffer", c)
page.route("**/api/locations*", d)
page.route(re.compile(r".*/api/get_contents\\?id=X"), e)
page.route(lambda url: "/api/get_contents?id=" in url, f)
page.route(make_pattern(), g)
""")
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "route"]
    calls.sort(key=lambda n: n.lineno)
    assert [_may_catch_buffer(c.args[0], {}) for c in calls] == [True, True, True, False, False, False, True]


def test_with_held_spool_is_gone():
    """It assumed an ID: scan puts the spool in the server's buffer, which it no
    longer does; nothing used it."""
    assert not hasattr(conftest, "with_held_spool")
    assert "with_held_spool" not in conftest.CONTAINER_FIXTURES


# --- with the container ---------------------------------------------------------------------

_MADE_UP = 868071   # no such spool on dev


def _dev_buffer(base_url: str) -> list:
    r = requests.get(f"{base_url}/api/state/buffer", timeout=10)
    r.raise_for_status()
    return r.json()


def _ready(page, base_url: str) -> None:
    page.goto(base_url)
    page.wait_for_function("() => typeof renderBuffer === 'function' && Array.isArray(state?.heldSpools)",
                           timeout=15_000)


def _page_read(page) -> dict:
    """The page's /api/state/buffer as the page reads it, and whether dev's FCC
    answered (it puts Cache-Control: no-store on every answer; a buffer answered
    in the browser has none)."""
    return page.evaluate("""() => fetch('/api/state/buffer').then(async (r) => ({
        buffer: await r.json(), fromFcc: /no-store/.test(r.headers.get('cache-control') || '') }))""")


def _save(page, sid: int) -> None:
    page.evaluate("(sid) => { state.heldSpools = [{id: sid, display: '#' + sid, color: 'ff0000'}];"
                  " renderBuffer(); }", sid)


def _until(page, predicate, what: str, timeout_ms: int = 5_000) -> None:
    waited = 0
    while not predicate():
        if waited >= timeout_ms:
            raise AssertionError(f"{what}: not seen in {timeout_ms} ms")
        page.wait_for_timeout(50)
        waited += 50


def _ids(buffer) -> list:
    return [s.get("id") for s in buffer if isinstance(s, dict)]


@pytest.mark.usefixtures("require_server")
def test_the_page_answers_its_own_buffer_and_dev_never_sees_its_save(page, base_url, request):
    _ready(page, base_url)
    _save(page, _MADE_UP)
    _until(page, lambda: _ids(request.node._fcc_buffer["buffer"]) == [_MADE_UP], "the page's save")
    read = _page_read(page)
    assert (_ids(read["buffer"]), read["fromFcc"]) == ([_MADE_UP], False), read
    assert _MADE_UP not in _ids(_dev_buffer(base_url))


@pytest.mark.usefixtures("require_server")
def test_a_later_catch_all_that_passes_requests_on_still_reaches_the_pages_buffer(page, base_url, request):
    passed_on = []

    def pass_on(route):
        passed_on.append(route.request.url)
        route.fallback()
    page.route("**/*", pass_on)
    _ready(page, base_url)
    _save(page, _MADE_UP)
    _until(page, lambda: _ids(request.node._fcc_buffer["buffer"]) == [_MADE_UP], "the page's save")
    read = _page_read(page)
    assert (_ids(read["buffer"]), read["fromFcc"]) == ([_MADE_UP], False), read
    assert any(u.endswith("/api/state/buffer") for u in passed_on), passed_on[:5]
    assert _MADE_UP not in _ids(_dev_buffer(base_url))


@pytest.mark.usefixtures("require_server")
def test_a_harness_answering_the_buffer_on_the_context_gets_the_pages_saves(page, base_url, request):
    saved = []

    def harness(route):
        if route.request.method == "POST":
            saved.append(_ids((route.request.post_data_json or {}).get("buffer", [])))
            route.fulfill(status=200, content_type="application/json", body='{"success": true}')
        else:
            route.fulfill(status=200, content_type="application/json", body="[]")
    page.context.route("**/api/state/buffer", harness)
    _ready(page, base_url)
    _save(page, _MADE_UP)
    _until(page, lambda: [_MADE_UP] in saved, "the harness's save")
    assert request.node._fcc_buffer["buffer"] == []


@pytest.mark.shared_buffer
@pytest.mark.usefixtures("require_server")
def test_a_test_marked_shared_buffer_reaches_devs_buffer(page, base_url, request):
    """Its page reads dev's buffer, answered by dev's FCC, and the test leaves
    dev's buffer as it found it (the page's card refresh after a load can save
    dev's spools back with fresher figures)."""
    before = _dev_buffer(base_url)
    try:
        _ready(page, base_url)
        assert not hasattr(request.node, "_fcc_buffer")
        read = _page_read(page)
        assert read["fromFcc"] is True, read
        assert _ids(read["buffer"]) == _ids(before), (read, before)
    finally:
        page.close()
        if _dev_buffer(base_url) != before:
            requests.post(f"{base_url}/api/state/buffer", json={"buffer": before}, timeout=10)
