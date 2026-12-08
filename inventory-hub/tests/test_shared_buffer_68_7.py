"""Group 68.7: no browser test reaches dev's shared scan buffer unless it says so.

The dashboard saves its whole scan buffer to the server (/api/state/buffer) on
any render the server didn't cause, and the server's buffer is shared: every
page loads it, and a blind slot-label scan loads its first spool. Browser tests
that put a spool in the page's buffer, or emptied it, wrote dev's (found
2026-11-15, Group 45's write-up). conftest's `context` fixture now answers
/api/state/buffer in the browser, from a buffer of the test's own, before any
page exists, unless the test carries `@pytest.mark.shared_buffer`.

Offline, the source check:
- Every route a test registers that could catch the buffer's URL, read with
  Playwright's own URL matcher against the run's --base-url (relative globs,
  globs inside braces, the host in any case), passes a request on with
  `route.fallback()`, which reaches the context's buffer. It never uses
  `route.continue_()`. It uses `route.fetch()` only where ALLOWED_FETCHES says
  why the request it fetches is never the buffer's: both send a request to the
  network past every route not yet asked.
- A handler is read with every function it hands its route to that the check
  can find: in its own file, or in a test module that file imports (a base
  class's helper). A route handed to a function the check can't find (an
  imported factory, a list's append) is reported, never passed (Group 68's
  review, D2 and D3).
- No test posts /api/buffer/clear to dev's FCC: the `clean_buffer` fixture is
  gone, because its clear emptied dev's buffer before four unmarked tests
  (review, D1).
- Every browser context a test makes itself owns its buffer (`own_the_buffer`)
  or never reaches dev (review, critic Y2).
- `with_held_spool` is gone.

With the container: the context answers the page's buffer (a save never
reaches dev), also under a later page catch-all that passes requests on; a
harness that answers the buffer on the context itself still gets the page's
saves; and a test marked `shared_buffer` reaches dev's buffer and leaves it as
it found it.

What the source check can't see: a route held by code the handler doesn't hand
it to (stored in an attribute, then passed on from another function), a pattern
or handler built in a way it can't read here (each is reported, not passed), a
request sent with `page.request` or Python's `requests` to any route other than
/api/buffer/clear, and the server's own buffer (state.GLOBAL_BUFFER), which a
test that posts a slot scan to dev's FCC still reads.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path
from urllib.parse import urljoin

import pytest
import requests

import conftest

TESTS = Path(__file__).resolve().parent
DEFAULT_BASE_URL = "http://localhost:8000"
PASSES_ON = ("continue_", "fetch")
# Functions that can take a route and can't pass its request on.
HARMLESS = frozenset({"isinstance", "id", "repr", "str", "print", "type", "len", "hash", "bool"})

# Every route.fetch() a route that could see the buffer reaches, by (file, function):
# (how many, why the request it fetches is never the buffer's). A fetch sends the
# request to the network past every route not yet asked, as continue_() does.
ALLOWED_FETCHES = {
    ("test_confirm_chain_reshow_e2e.py", "_fulfil_with_extra_rows"): (
        1, "_route calls it only for GET /api/locations and /api/dashboard_pulse, to add made-up rows "
           "to the real answer"),
    ("test_core1_return_ejectall_e2e.py", "_fulfil_printer_map"): (
        1, "_route calls it only for GET /api/printer_map"),
    ("test_core1_return_ejectall_e2e.py", "_fulfil_with_extra_rows"): (
        1, "_route calls it only for GET /api/locations and /api/dashboard_pulse"),
    ("test_deposit_card_race_e2e.py", "_route"): (
        1, "only for GET /api/locations, after _route has answered /api/state/buffer itself"),
    ("test_honest_empties_e2e.py", "_route"): (
        2, "only for GET /api/locations and /api/dashboard_pulse, after _route has answered "
           "/api/state/buffer itself"),
    ("test_move_result_consumers_e2e.py", "_route"): (
        1, "only for GET /api/locations, after _route has answered /api/state/buffer itself"),
}

# Where a test may name /api/buffer/clear: (file, function or None for module level) -> why
# it never reaches dev's FCC.
ALLOWED_BUFFER_CLEARS = {
    ("test_assignment_logic.py", "test_buffer_clear_endpoint"): (
        "the app's own Flask test client, in this process"),
    ("test_route_table_pin.py", None): "the route table's pin names the route",
}


def _url_matches():
    try:
        from playwright._impl._helper import url_matches
    except ImportError as exc:   # pragma: no cover - only on a Playwright that moved it
        raise AssertionError(
            "Playwright's URL matcher (playwright._impl._helper.url_matches) is gone, so this check "
            f"can't read route patterns as Playwright does ({exc}). Find where this Playwright keeps "
            "it, and teach the check.") from exc
    return url_matches


@pytest.fixture(scope="module")
def base_url_of_run(pytestconfig) -> str:
    """The base URL every fixture-made context gets (pytest.ini's --base-url): Playwright
    resolves a relative route pattern against it."""
    return pytestconfig.getoption("base_url", default=None) or DEFAULT_BASE_URL


# --- offline: the source check -------------------------------------------------------------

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


def _may_catch_buffer(pattern, consts, base_url: str) -> bool:
    """Whether a route's URL pattern could match the buffer's URL, as Playwright matches
    it. A pattern it can't read counts as one that could."""
    buffer_url = urljoin(base_url, "/api/state/buffer")
    text = _strings_of(pattern, consts)
    if text is not None:
        return bool(_url_matches()(base_url, buffer_url, text))
    if (isinstance(pattern, ast.Call) and isinstance(pattern.func, ast.Attribute)
            and pattern.func.attr == "compile" and pattern.args):
        rx = _strings_of(pattern.args[0], consts)
        if rx is not None and "**" not in rx:
            return re.search(rx, buffer_url) is not None
        return True
    if isinstance(pattern, ast.Lambda) and isinstance(pattern.body, ast.Compare):
        cmp = pattern.body
        arg = pattern.args.args[0].arg if pattern.args.args else None
        if (len(cmp.ops) == 1 and isinstance(cmp.ops[0], ast.In) and isinstance(cmp.comparators[0], ast.Name)
                and cmp.comparators[0].id == arg):
            text = _strings_of(cmp.left, consts)
            if text is not None:
                return all(part in buffer_url for part in text.split("**") if part)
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


def _params(fn) -> list:
    a = fn.args
    return [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]


def _route_param(fn):
    """The parameter a handler takes its route in: its first, after self or cls."""
    names = [n for n in _params(fn) if n not in ("self", "cls")]
    return names[0] if names else None


def _name_of(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


class _Modules:
    """Every module under a folder, parsed once: its functions by name and the modules
    of that folder it imports."""

    def __init__(self, root: Path):
        self.root = root
        self.mods: dict = {}
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            defs: dict = {}
            for n in ast.walk(tree):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    defs.setdefault(n.name, []).append(n)
            imported = []
            for n in ast.walk(tree):
                if isinstance(n, ast.ImportFrom) and n.module and not n.level:
                    imported.append(n.module)
                elif isinstance(n, ast.Import):
                    imported.extend(a.name for a in n.names)
            self.mods[path] = (tree, defs, [root / (m.replace(".", "/") + ".py") for m in imported])

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def defs(self, path: Path, name):
        """(path, def) for each function of that name in this module, else in the modules
        of this folder it imports, and theirs."""
        if not name:
            return []
        own = self.mods[path][1].get(name)
        if own:
            return [(path, d) for d in own]
        found, seen, todo = [], {path}, [path]
        while todo:
            for q in self.mods[todo.pop()][2]:
                if q in self.mods and q not in seen:
                    seen.add(q)
                    todo.append(q)
                    found.extend((q, d) for d in self.mods[q][1].get(name, []))
        return found


def _reach(mods: _Modules, path: Path, fn, routes: set, seen: set, out: dict) -> None:
    """Note in `out` each continue_ / fetch `fn` reaches, as (file, function, line), and
    each call handing the route (held in any of `routes`) to a function the check can't
    find. A function inside `fn` takes a route in its first parameter too (a factory's
    handler)."""
    key = (path, id(fn), frozenset(routes))
    if key in seen:
        return
    seen.add(key)
    routes = set(routes)
    for inner in ast.walk(fn):
        if inner is not fn and isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            routes.add(_route_param(inner))
    routes.discard(None)
    name = getattr(fn, "name", "<lambda>")
    for n in ast.walk(fn):
        if isinstance(n, ast.Attribute) and n.attr in PASSES_ON:
            out[n.attr].add((mods.rel(path), name, n.lineno))
        if not isinstance(n, ast.Call):
            continue
        positions = [i for i, a in enumerate(n.args) if isinstance(a, ast.Name) and a.id in routes]
        keywords = {k.arg for k in n.keywords if k.arg and isinstance(k.value, ast.Name) and k.value.id in routes}
        if not positions and not keywords:
            continue
        callee = _name_of(n.func)
        if isinstance(n.func, ast.Name) and callee in HARMLESS:
            continue
        targets = mods.defs(path, callee)
        if not targets:
            out["unread"].add(f"{mods.rel(path)}:{n.lineno} {ast.unparse(n.func)}(...) gets the route")
            continue
        for tpath, d in targets:
            params = _params(d)
            if params and params[0] in ("self", "cls") and isinstance(n.func, ast.Attribute):
                params = params[1:]
            names = {params[i] for i in positions if i < len(params)} | keywords
            _reach(mods, tpath, d, names or set(params), seen, out)


def _read_handler(mods: _Modules, path: Path, handler, out: dict) -> None:
    """What a route's handler reaches (see _reach); a handler it can't find is unread."""
    def unread(why):
        out["unread"].add(f"{mods.rel(path)}:{handler.lineno} {ast.unparse(handler)[:60]}: {why}")

    def own_attributes(nodes):
        for node in nodes:
            for n in ast.walk(node):
                if isinstance(n, ast.Attribute) and n.attr in PASSES_ON:
                    out[n.attr].add((mods.rel(path), "<route call>", n.lineno))

    if isinstance(handler, ast.Lambda):
        _reach(mods, path, handler, {_route_param(handler)}, set(), out)
    elif isinstance(handler, (ast.Name, ast.Attribute)):
        targets = mods.defs(path, _name_of(handler))
        if not targets:
            unread("the check can't find this handler")
        for tpath, d in targets:
            _reach(mods, tpath, d, {_route_param(d)}, set(), out)
    elif isinstance(handler, ast.Call):
        callee = _name_of(handler.func)
        if callee == "partial" and handler.args:
            # functools.partial(h, ...): h gets the route in a parameter the partial doesn't bind.
            targets = mods.defs(path, _name_of(handler.args[0]))
            if not targets:
                unread("the check can't find the function this partial wraps")
            for tpath, d in targets:
                _reach(mods, tpath, d, set(_params(d)) - {"self", "cls"}, set(), out)
            own_attributes(handler.args[1:] + [k.value for k in handler.keywords])
        else:
            # A factory: the handler it makes is a function inside it.
            targets = mods.defs(path, callee)
            if not targets:
                unread("the check can't find the function that makes this handler")
            for tpath, d in targets:
                _reach(mods, tpath, d, set(), set(), out)
            own_attributes(handler.args + [k.value for k in handler.keywords])
    else:
        unread("the check can't read this handler")


def _route_sites(base_url: str, root: Path = TESTS):
    """(file, line, pattern text, handler text, what it reaches) for every route that
    could catch the buffer's URL; what it reaches is {'continue_', 'fetch', 'unread'}."""
    mods = _Modules(root)
    sites = []
    for path, (tree, _defs, _imported) in mods.mods.items():
        consts = _module_strings(tree)
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "route"):
                continue
            args = list(n.args) + [k.value for k in n.keywords if k.arg in ("url", "handler")]
            if len(args) < 2:
                continue    # a Flask app.route decorator, not a browser route
            pattern, handler = args[0], args[1]
            if not _may_catch_buffer(pattern, consts, base_url):
                continue
            out = {"continue_": set(), "fetch": set(), "unread": set()}
            _read_handler(mods, path, handler, out)
            sites.append((mods.rel(path), n.lineno, ast.unparse(pattern), ast.unparse(handler)[:60], out))
    return sites


def _fetch_counts(sites) -> dict:
    """How many distinct route.fetch() calls each (file, function) holds that a route
    which could see the buffer reaches."""
    counts: dict = {}
    for f, func, line in {hit for *_rest, out in sites for hit in out["fetch"]}:
        counts.setdefault((f, func), set()).add(line)
    return {k: len(v) for k, v in counts.items()}


def test_no_route_that_could_catch_the_buffer_sends_a_request_past_it(base_url_of_run):
    """A handler that passes a request on with route.continue_() (or fetches it with
    route.fetch()) sends it to the network past every route not yet asked, the
    context's own buffer among them, so a buffer save reached dev's shared buffer.
    route.fallback() asks those routes first, then the network, as before. Every route
    a test registers whose pattern could match /api/state/buffer is held to that,
    with every function it hands the route to; a pattern or handler this check can't
    read counts as one that could."""
    sites = _route_sites(base_url_of_run)
    assert len(sites) >= 30, f"the check reads too few routes ({len(sites)}): its reading broke"
    bad = [f"{f}:{line}  .route({pat}, {h}) reaches continue_() at "
           + ", ".join(f"{cf}:{cl} ({cfn})" for cf, cfn, cl in sorted(out["continue_"]))
           for f, line, pat, h, out in sites if out["continue_"]]
    assert not bad, (
        "These route handlers could see the page's /api/state/buffer and pass a request on "
        "to the network past the browser context's own buffer, so a buffer save would reach "
        "dev's shared one. Pass it on with route.fallback() instead (it asks the routes "
        "registered before this one, then the network), or answer it:\n  " + "\n  ".join(bad))
    counts = _fetch_counts(sites)
    unlisted = [f"{f}: {func} holds {n} route.fetch() call(s)"
                for (f, func), n in sorted(counts.items())
                if ALLOWED_FETCHES.get((f, func), (None,))[0] != n]
    assert not unlisted, (
        "route.fetch() sends a request to the network past every route not yet asked, the "
        "context's own buffer among them. These are reached by a route that could see "
        "/api/state/buffer and aren't in ALLOWED_FETCHES with that count. Fetch only a path "
        "the handler has told apart from the buffer, and list it there with why:\n  "
        + "\n  ".join(unlisted))
    stale = [f"{f}: {func}" for (f, func) in sorted(ALLOWED_FETCHES) if (f, func) not in counts]
    assert not stale, ("ALLOWED_FETCHES lists fetches no route reaches any more; take them out:\n  "
                       + "\n  ".join(stale))
    unread = [f"{f}:{line}  .route({pat}, {h}): " + "; ".join(sorted(out["unread"]))
              for f, line, pat, h, out in sites if out["unread"]]
    assert not unread, (
        "This check can't read where these routes' handlers hand the route, so it can't tell "
        "whether they pass a request to dev past the page's own buffer. Hand it only to "
        "functions defined in the file or in a test module it imports, or teach the check:\n  "
        + "\n  ".join(unread))


def test_the_check_reads_what_it_must(base_url_of_run):
    """The source check's reading of a pattern, on made-up sources, against Playwright's
    own matcher: a catch-all glob, an api glob, the buffer's own path, relative globs,
    a '*' inside braces and the host in capitals could catch the buffer (each but the
    first three read as unable to before Group 68's review, D3); another path, a regex
    for another path, a predicate testing for another path, a query string and the path
    in capitals can't; a pattern it can't read could."""
    tree = ast.parse("""
page.route("**/*", a)
page.route("**/api/**", b)
page.route("**/api/state/buffer", c)
page.route("/api/state/buffer", c)
page.route("api/state/buffer", c)
page.route("**/api/{state/*,logs}", c)
page.route("http://LOCALHOST:8000/api/state/buffer", c)
page.route("**/api/locations*", d)
page.route(re.compile(r".*/api/get_contents\\?id=X"), e)
page.route(lambda url: "/api/get_contents?id=" in url, f)
page.route("**/api/state/buffer?*", d)
page.route("**/API/state/buffer", d)
page.route(make_pattern(), g)
""")
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "route"]
    calls.sort(key=lambda n: n.lineno)
    got = [_may_catch_buffer(c.args[0], {}, base_url_of_run) for c in calls]
    assert got == [True] * 7 + [False] * 5 + [True], list(zip([ast.unparse(c.args[0]) for c in calls], got))


MADE_UP_HELPERS = '''
class Base:
    def _json(self, route, body):
        route.continue_()


def make_handler(n):
    def handler(route):
        route.fetch()
    return handler
'''

MADE_UP_TESTS = '''
import functools
from helpers_mod import Base, make_handler
held = []


class Harness:
    def __init__(self, page):
        page.context.route("**/*", self._handle)
    def _handle(self, route):
        self._route(route)
    def _route(self, route):
        route.continue_()


class Helper(Base):
    def __init__(self, page):
        page.route("**/*", self._any)
    def _any(self, route):
        self._json(route, {})


def passes_on(route, tag=None):
    route.continue_()


def stores(route):
    held.append(route)


page.route("**/*", make_handler(1))
page.route("**/*", functools.partial(passes_on, tag=2))
page.route("**/*", unknown_factory(3))
page.route("**/*", stores)
page.route("**/api/locations*", passes_on)
page.route("**/*", lambda route: route.fallback())
page.route("**/*", lambda route: isinstance(route, object) or route.fallback())
'''


def test_the_check_follows_what_a_handler_hands_the_route_to(tmp_path, base_url_of_run):
    """A handler that hands its route to a method (FakeBackend's _handle -> _route, D2),
    to a base class's helper in a test module it imports, to a factory's inner handler
    or to a partial of a function that passes it on is read through to the continue_ or
    fetch it reaches; a route handed to a function the check can't find (an unknown
    factory, a list's append) is unread; a pattern that can't catch the buffer isn't a
    site; a harmless builtin taking the route is no pass-on."""
    (tmp_path / "helpers_mod.py").write_text(MADE_UP_HELPERS, encoding="utf-8")
    (tmp_path / "test_made_up.py").write_text(MADE_UP_TESTS, encoding="utf-8")
    sites = {(f, line): out for f, line, _pat, _h, out in _route_sites(base_url_of_run, tmp_path)}

    def at(line_text):
        line = MADE_UP_TESTS.splitlines().index(line_text) + 1
        return sites.get(("test_made_up.py", line))

    def passes(out):
        return {kind for kind in ("continue_", "fetch") if out[kind]}, bool(out["unread"])

    assert passes(at('        page.context.route("**/*", self._handle)')) == ({"continue_"}, False)
    assert passes(at('        page.route("**/*", self._any)')) == ({"continue_"}, False)
    assert passes(at('page.route("**/*", make_handler(1))')) == ({"fetch"}, False)
    assert passes(at('page.route("**/*", functools.partial(passes_on, tag=2))')) == ({"continue_"}, False)
    assert passes(at('page.route("**/*", unknown_factory(3))')) == (set(), True)
    assert passes(at('page.route("**/*", stores)')) == (set(), True)
    assert at('page.route("**/api/locations*", passes_on)') is None
    assert passes(at('page.route("**/*", lambda route: route.fallback())')) == (set(), False)
    assert passes(at('page.route("**/*", lambda route: isinstance(route, object) or route.fallback())')) == (set(), False)


def test_with_held_spool_and_clean_buffer_are_gone():
    """with_held_spool assumed an ID: scan puts the spool in the server's buffer, which it
    no longer does; nothing used it. clean_buffer posted /api/buffer/clear to dev's FCC
    at setup, emptying the buffer every dashboard on dev shares, and its four users
    weren't marked shared_buffer (Group 68's review, D1); each page's buffer is its own
    and starts empty, so it did nothing for them."""
    for gone in ("with_held_spool", "clean_buffer"):
        assert not hasattr(conftest, gone), gone
        assert gone not in conftest.CONTAINER_FIXTURES, gone


def _enclosing_functions(tree) -> dict:
    """node -> the name of the function it sits in (None at module level)."""
    owner: dict = {}

    def visit(node, name):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else name
            owner[child] = inner
            visit(child, inner)
    visit(tree, None)
    return owner


def _docstrings(tree) -> set:
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def test_no_test_clears_devs_buffer():
    """A test that names /api/buffer/clear could post it to dev's FCC, which empties the
    buffer every dashboard on dev shares (D1: clean_buffer did, before four unmarked
    tests). No test may, marked shared_buffer or not: such a test leaves dev's buffer as
    it found it. Only the places in ALLOWED_BUFFER_CLEARS name it, each saying why it
    never reaches dev."""
    here = Path(__file__).name
    found, used = [], set()
    for path in sorted(TESTS.rglob("*.py")):
        if "__pycache__" in path.parts or path.name == here:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        owner, docs = _enclosing_functions(tree), _docstrings(tree)
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Constant) and isinstance(n.value, str)) or id(n) in docs:
                continue
            if "/api/buffer/clear" not in n.value:
                continue
            key = (path.relative_to(TESTS).as_posix(), owner.get(n))
            if key in ALLOWED_BUFFER_CLEARS:
                used.add(key)
            else:
                found.append(f"{key[0]}:{n.lineno} (in {key[1] or 'the module'})")
    assert not found, (
        "These name /api/buffer/clear, which empties dev's shared scan buffer when it reaches "
        "dev's FCC. A browser test's page has a buffer of its own that starts empty "
        "(conftest's context fixture); a test of the route itself uses the app's test "
        "client. Take it out, or list it in ALLOWED_BUFFER_CLEARS with why it never reaches "
        "dev:\n  " + "\n  ".join(found))
    stale = sorted(set(ALLOWED_BUFFER_CLEARS) - used)
    assert not stale, f"ALLOWED_BUFFER_CLEARS lists places that no longer name the route: {stale}"


def test_every_context_a_test_makes_owns_its_buffer_or_never_reaches_dev():
    """conftest's `context` fixture gives each page a buffer of its own; a context a test
    makes itself (browser.new_context) has none, so its dashboard read dev's shared
    buffer every 2 s (critic Y2: `sharp`). Each one calls conftest.own_the_buffer, aborts
    every request, or comes from `_isolated_chromium`, whose browser has no route to any
    network."""
    bad = []
    for path in sorted(TESTS.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        funcs = {}
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for inner in ast.walk(n):
                    funcs.setdefault(id(inner), n)
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "new_context"):
                continue
            if isinstance(n.func.value, ast.Name) and n.func.value.id == "_isolated_chromium":
                continue
            fn = funcs.get(id(n))
            body = ast.unparse(fn) if fn is not None else ""
            owns = "own_the_buffer(" in body
            aborts = re.search(r"""\.route\(\s*['"]\*\*/\*['"],\s*lambda (\w+): \1\.abort\(\)\s*\)""", body)
            if not (owns or aborts):
                bad.append(f"{path.relative_to(TESTS).as_posix()}:{n.lineno} "
                           f"(in {fn.name if fn is not None else 'the module'})")
    assert not bad, (
        "These browser contexts are made by the test itself, so conftest's context fixture "
        "never gives their pages a buffer of their own, and a dashboard they load reads dev's "
        "shared buffer. Call conftest.own_the_buffer(page, []) before page.goto (as "
        "test_audit_double_click_58_e2e.py's `board` does), or abort every request:\n  "
        + "\n  ".join(bad))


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
