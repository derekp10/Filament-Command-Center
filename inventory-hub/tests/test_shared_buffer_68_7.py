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
  globs inside braces, the host in any case, a compiled regex with its flags),
  passes a request on with `route.fallback()`, which reaches the context's
  buffer. It never uses `route.continue_()`. It uses `route.fetch()` only where
  ALLOWED_FETCHES says why the request it fetches is never the buffer's: both
  send a request to the network past every route not yet asked. A pattern held
  in a name is read where the route call reads it, from that name's one binding
  in the scope that binds it; a parameter is any pattern.
- A handler is read with every function it hands its route to that the check
  can find: one the file defines or imports from a test module, a method of
  self by its name in the file or the test modules it imports, and
  `module.function` in that test module. A route handed to a function the check
  can't find (an imported factory, a list's append, another object's method), a
  handler or a function that is a parameter, a route handed on inside a tuple, a
  list, a dict or a starred argument, and a `.route(*args)` are reported, never
  passed (Group 68's review, D2 and D3; the check of its fixes, K1). A name
  given the route (`r = route`, `r = route if x else None`) holds it too, and so
  does a `*args` parameter a call fills past the named ones, or that a factory's
  inner function takes it in; a decorated handler or function (its decorator
  may hand the route anywhere: a staticmethod's or classmethod's is read), and
  a route kept in a slot or an attribute (`held[0] = route`), are reported; a
  route call's url= and handler= are read by name (the end check of Group 68,
  B6: each of the first three read as a pass, and handler= before url= read
  the handler as the pattern).
- No test names /api/buffer/clear, however its address is put together (a
  relative path, a `+` of pieces, an f-string, a urljoin, a str.join or a
  posixpath.join, the path split across their pieces too): the `clean_buffer`
  fixture is gone, because its clear emptied dev's buffer before four unmarked
  tests (review, D1; the check of its fixes, K2; the end check of Group 68, B7).
  No test posts /api/state/buffer (by `.post()`, `.request("POST", ...)` or
  `.fetch(..., method="POST")`) unless it is marked `shared_buffer` or
  ALLOWED_BUFFER_POSTS says why it never reaches dev (K2; B7).
- Either address is read as Werkzeug reads it: a urljoin as it resolves too,
  dot segments resolved and runs of '/' made one; and conftest judges each
  request a test sends through requests (a redirect's hop too) or a Playwright
  request context as it goes, refusing unsent one that would write dev's
  buffer however its address was put together (the check of the end check's
  fixes, N8: a urljoin's `./`, `../` or replaced last segment, and a doubled
  slash Werkzeug redirects, each read as another path).
- Every browser context or page a test makes itself (browser.new_context,
  browser.new_page, the new_context fixture, launch_persistent_context) is owned
  by the function that makes it before any page of it loads, or never reaches
  dev (review, critic Y2; K2): `own_the_buffer` on the context owns all of its
  pages, and on a page owns that page alone, so each page it names is owned, by
  itself or by its context; an abort of every request owns what it is put on,
  and only from where it is put on; and a persistent context's own page
  (`context.pages[0]`) is one of its pages (the end check of Group 68, B5: an
  abort anywhere in the function, owning a sibling page, and that page loaded
  before its context was owned, each passed); an abort with `times=` owns
  nothing (the check of the end check's fixes, N6).
- Every browser context owns a buffer of its own from its birth, in every test
  but one marked `shared_buffer` (conftest wraps Browser.new_context,
  Browser.new_page and BrowserType.launch_persistent_context), so a page the
  rule above can't see is owned all the same (N6, N7, N12, N13: a page it
  couldn't name, `page.context.new_page()`, a sibling a helper makes, a
  persistent context's page through an `if` or a loop, an abort with `times=`,
  an own_the_buffer in a handler, a branch or a later lap, or on a name bound
  again, each passed while its dashboard read dev's buffer); proved in a
  browser with no network.
- `with_held_spool` is gone.

With the container: the context answers the page's buffer (a save never
reaches dev), also under a later page catch-all that passes requests on; a
harness that answers the buffer on the context itself still gets the page's
saves; and a test marked `shared_buffer` reaches dev's buffer and leaves it as
it found it.

What the source check can't see: a route held by code the handler doesn't hand
it to, a route taken out of a *args or **kw parameter by a subscript (`args[0]`,
`kw["route"]`) and handed on, a factory's decorated inner handler (the check of
the end check's fixes, N9: each passed; conftest judges every route.continue_()
and route.fetch() as it goes, answering a pass of the page's buffer request from
its own buffer instead, and fails the test), a method of self taken by
its name from any class in the file before the calling class's own bases in a
test module it imports (B6), a pattern
or handler built in a way it can't read here (each is reported, not passed), a
request to any route other than /api/buffer/clear sent with `page.request` or
Python's `requests` (and a POST of /api/state/buffer whose address is held in a
name, or whose method is), an address put together at run time (`.format()`, a
`%`, a PurePosixPath, a name holding part of it, a join of a list held in a
name: conftest refuses at run time a request a test sends that would write
dev's buffer, N8), a page loaded inside
a class's method or by a helper more than one call deep, a context a helper
makes and returns for its caller to own (the function that makes one owns it),
a page made by `new_page()` on a browser whose name doesn't say it is one, and
the server's own buffer (state.GLOBAL_BUFFER), which a test that posts a slot
scan to dev's FCC still reads. The context rule also reads an own_the_buffer
where it is written, not when it runs (in a handler, a branch or a later lap),
a name bound again to a second context as the first, and neither a page held
through an `if` or a loop, a page a helper makes, nor an `unroute`: each is
covered at run time by the birth ownership above, which in turn doesn't see
the async API, a browser reached through connect_over_cdp, or a test that
takes the birth route off (`context.unroute_all()`) before a page loads.
"""
from __future__ import annotations

import ast
import itertools
import posixpath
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
    ("test_shared_buffer_68_7.py", "_fetches_the_buffer"): (
        1, "it proves conftest's run-time refusal of such a fetch (N9), in a browser with no network "
           "and at a made-up host"),
}

# Every route.continue_() a route that could see the buffer reaches, by (file, function): why
# it is no pass to dev (the check of the end check's fixes, N9).
ALLOWED_PASSES = {
    ("test_shared_buffer_68_7.py", "_passes_the_buffer_on"): (
        "it proves conftest's run-time answer to such a pass (N9), in a browser with no network and "
        "at a made-up host"),
}

# Where a test may name /api/buffer/clear: (file, function or None for module level) -> why
# it never reaches dev's FCC.
ALLOWED_BUFFER_CLEARS = {
    ("conftest.py", "devs_buffer_write"): (
        "it compares the path of a request a test sends with the route, to refuse that request "
        "unsent (the check of the end check's fixes, N8)"),
    ("test_assignment_logic.py", "test_buffer_clear_endpoint"): (
        "the app's own Flask test client, in this process"),
    ("test_route_table_pin.py", None): "the route table's pin names the route",
}

# Where a test may post /api/state/buffer with no shared_buffer mark: (file, function) -> why
# it never reaches dev's FCC.
ALLOWED_BUFFER_POSTS = {
    ("test_shared_buffer_68_7.py", "test_conftest_refuses_a_buffer_write_unsent"): (
        "a made-up host (fcc.invalid) that resolves nowhere, and conftest refuses it unsent: it "
        "proves that refusal"),
    ("test_l316_charact_pulse_state.py", "test_state_buffer_roundtrip_post_then_get"): (
        "the app's own Flask test client, in this process"),
    ("test_l316_charact_pulse_state.py", "test_state_buffer_post_without_key_resets_to_empty"): (
        "the app's own Flask test client, in this process"),
    ("test_l316_charact_pulse_state.py", "test_state_buffer_post_non_list_value_rejected_400"): (
        "the app's own Flask test client, in this process"),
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


_RE_FLAGS = {"I": re.I, "IGNORECASE": re.I, "M": re.M, "MULTILINE": re.M, "S": re.S, "DOTALL": re.S,
             "X": re.X, "VERBOSE": re.X, "A": re.A, "ASCII": re.A, "U": re.U, "UNICODE": re.U}


def _regex_flags(call):
    """The flags a re.compile call passes (0 for none), or None when the check can't read
    them: `re.I`, `flags=re.IGNORECASE | re.S` and the like are read."""
    node = call.args[1] if len(call.args) > 1 else next(
        (k.value for k in call.keywords if k.arg == "flags"), None)

    def read(n):
        if n is None or (isinstance(n, ast.Constant) and n.value == 0):
            return 0
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr):
            left, right = read(n.left), read(n.right)
            return None if left is None or right is None else left | right
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "re":
            return _RE_FLAGS.get(n.attr)
        return None
    return read(node)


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
        flags = _regex_flags(pattern)
        if rx is None or "**" in rx or flags is None:
            return True
        try:
            # Compiled with its flags, as Playwright matches it (the check of the review's
            # fixes, K1: they were dropped, so a re.I pattern read as no match).
            return bool(_url_matches()(base_url, buffer_url, re.compile(rx, flags)))
        except Exception:   # a regex re can't compile, or flags Playwright refuses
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


_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _params(fn) -> list:
    a = fn.args
    return [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]


def _all_params(fn) -> list:
    return _params(fn) + [v.arg for v in (fn.args.vararg, fn.args.kwarg) if v is not None]


def _route_param(fn):
    """The parameter a handler takes its route in: its first, after self or cls; else its
    *args, which then holds it (the end check of Group 68, B6: a factory's `def
    wrapped(*args, **kw)` took no route, so its `fn(*args, **kw)` went unread)."""
    names = [n for n in _params(fn) if n not in ("self", "cls")]
    if names:
        return names[0]
    return fn.args.vararg.arg if getattr(fn.args, "vararg", None) is not None else None


def _name_of(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _own_nodes(scope) -> list:
    """A scope's own nodes: all of its body but the insides of a def, a lambda or a class
    there (their names are the scope's, what they hold isn't)."""
    own = []
    todo = list(scope.body) if isinstance(scope.body, list) else [scope.body]
    while todo:
        n = todo.pop()
        own.append(n)
        if not isinstance(n, (*_SCOPES, ast.ClassDef)):
            todo.extend(ast.iter_child_nodes(n))
    return own


def _bindings(scope) -> dict:
    """{name: [what binds it in this scope]}, each the string of a `name = "literal"`, a
    def, ("from", module, name) for `from module import name`, ("import", module) for an
    import of a module, or None for any other binding (a parameter, any other assignment,
    a loop's name). A name declared global or nonlocal here isn't the scope's; one that a
    function inside the scope declares so also gets a None, since that function can bind
    it again. Kept on the node."""
    got = getattr(scope, "_fcc_bindings", None)
    if got is not None:
        return got
    own = _own_nodes(scope)
    literal = {}
    for n in own:
        target = (n.targets[0] if isinstance(n, ast.Assign) and len(n.targets) == 1
                  else n.target if isinstance(n, ast.AnnAssign) else None)
        if (isinstance(target, ast.Name) and isinstance(n.value, ast.Constant)
                and isinstance(n.value.value, str)):
            literal[id(target)] = n.value.value
    got = {}
    if isinstance(scope, _SCOPES):
        for name in _all_params(scope):
            got.setdefault(name, []).append(None)
    for n in own:
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            got.setdefault(n.id, []).append(literal.get(id(n)))
        elif isinstance(n, (*_DEFS, ast.ClassDef)):
            got.setdefault(n.name, []).append(n if isinstance(n, _DEFS) else None)
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                got.setdefault(a.asname or a.name, []).append(
                    ("from", n.module, a.name) if n.module and not n.level else None)
        elif isinstance(n, ast.Import):
            for a in n.names:
                got.setdefault(a.asname or a.name.split(".")[0], []).append(
                    ("import", a.name if a.asname else a.name.split(".")[0]))
        elif isinstance(n, ast.ExceptHandler) and n.name:
            got.setdefault(n.name, []).append(None)
    mine = {name for n in own if isinstance(n, (ast.Global, ast.Nonlocal)) for name in n.names}
    theirs = {name for n in ast.walk(scope) if isinstance(n, (ast.Global, ast.Nonlocal)) for name in n.names}
    for name in mine:
        got.pop(name, None)
    for name in theirs - mine:
        if name in got:
            got[name].append(None)
    scope._fcc_bindings = got
    return got


def _visible_strings(tree, chain) -> dict:
    """The names code in `chain` (the functions it sits in, outermost first) reads as one
    string literal: a name reads as a string only where the innermost scope that binds it
    binds it once, to that literal, and a parameter reads as any string (the check of the
    review's fixes, K1: any same-named assignment anywhere in the file was read for a
    helper's parameter)."""
    names = {}
    for scope in [tree, *chain]:
        for name, bound in _bindings(scope).items():
            names[name] = bound[0] if len(bound) == 1 and isinstance(bound[0], str) else None
    return names


def _bound_as_parameter(name, chain) -> bool:
    """Is `name`, read by code in `chain`, a parameter of the innermost function there
    that binds it?"""
    for fn in reversed(chain):
        if name in _all_params(fn):
            return True
        if name in _bindings(fn):
            return False
    return False


def _scope_chains(tree):
    """({id(def or lambda): the functions it sits in}, [(call, the functions it sits in)]),
    each chain outermost first, the calls in the order they are written."""
    funcs, calls, todo = {}, [], [(tree, ())]
    while todo:
        node, chain = todo.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call):
                calls.append((child, list(chain)))
            if isinstance(child, _SCOPES):
                funcs[id(child)] = list(chain)
                todo.append((child, chain + (child,)))
            else:
                todo.append((child, chain))
    calls.sort(key=lambda pair: (pair[0].lineno, pair[0].col_offset))
    return funcs, calls


class _Modules:
    """Every module under a folder, parsed once: its functions by name, the modules of
    that folder it imports, and the functions each function and call sits in."""

    def __init__(self, root: Path):
        self.root = root
        self.mods: dict = {}
        self._scopes: dict = {}
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            defs: dict = {}
            for n in ast.walk(tree):
                if isinstance(n, _DEFS):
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

    def module(self, dotted: str):
        """The module of this folder a dotted name names, or None."""
        path = self.root / (dotted.replace(".", "/") + ".py")
        return path if path in self.mods else None

    def scopes(self, path: Path):
        """_scope_chains for a module, worked out once."""
        if path not in self._scopes:
            self._scopes[path] = _scope_chains(self.mods[path][0])
        return self._scopes[path]

    def chain_of(self, path: Path, fn) -> list:
        """The functions `fn` sits in, outermost first, then `fn` itself."""
        return self.scopes(path)[0].get(id(fn), []) + [fn]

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


def _binding_of(mods: _Modules, path: Path, name, chain):
    """What binds `name` where code in `chain` reads it: the list from the innermost scope
    there that binds it (the module last), or None."""
    for scope in [*reversed(chain), mods.mods[path][0]]:
        bound = _bindings(scope).get(name)
        if bound is not None:
            return bound
    return None


def _named_defs(mods: _Modules, path: Path, name, chain, depth=0):
    """(path, def) for each function `name` can be where code in `chain` reads it: what the
    innermost scope that binds it binds it to, a def or a `from <test module> import`; None
    for a name bound any other way (a parameter, an assignment) or bound nowhere here."""
    bound = _binding_of(mods, path, name, chain)
    if not bound:
        return None
    if all(isinstance(b, _DEFS) for b in bound):
        return [(path, d) for d in bound]
    if depth < 5 and len(bound) == 1 and isinstance(bound[0], tuple) and bound[0][0] == "from":
        source = mods.module(bound[0][1])
        return _named_defs(mods, source, bound[0][2], [], depth + 1) if source else None
    return None


def _module_named(mods: _Modules, path: Path, name, chain):
    """The test module a name is where code in `chain` reads it (`import backend_mod as
    be`, `from pkg import mod`), or None."""
    bound = _binding_of(mods, path, name, chain)
    if not bound or len(bound) != 1 or not isinstance(bound[0], tuple):
        return None
    b = bound[0]
    return mods.module(b[1] if b[0] == "import" else f"{b[1]}.{b[2]}")


def _function_of(mods: _Modules, path: Path, node, chain, kind):
    """([(path, def)], "") for each function a handler or a callee written as `node` can
    be, where code in `chain` reads it, or (None, why the check can't tell). A bare name is
    what binds it there, never a parameter; `self.x` is a method by its name, in the file
    or the test modules it imports; `module.x` is x in that test module; anything else is
    unread (the check of the review's fixes, K1: a bare name was any def of that name in
    the file, so `be.handle` and a parameter `handle` read as the file's own `handle`)."""
    if isinstance(node, ast.Lambda):
        return [(path, node)], ""
    if isinstance(node, ast.Name):
        if _bound_as_parameter(node.id, chain):
            return None, f"this {kind} is a parameter, so the check can't tell what it is"
        return _named_defs(mods, path, node.id, chain) or None, f"the check can't find this {kind}"
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name):
            if node.value.id in ("self", "cls"):
                return mods.defs(path, node.attr) or None, f"the check can't find this {kind}"
            module = _module_named(mods, path, node.value.id, chain)
            if module is not None:
                found = [(module, d) for d in mods.mods[module][1].get(node.attr, [])]
                return found or None, f"the check can't find this {kind}"
        return None, f"the check can't tell what this {kind} is a method of"
    return None, f"the check can't read this {kind}"


def _may_be(node, routes) -> bool:
    """Could this expression's value be the route itself (`route`, `route if x else None`,
    `route or other`)?"""
    if isinstance(node, ast.Name):
        return node.id in routes
    if isinstance(node, ast.IfExp):
        return _may_be(node.body, routes) or _may_be(node.orelse, routes)
    if isinstance(node, ast.BoolOp):
        return any(_may_be(v, routes) for v in node.values)
    if isinstance(node, ast.NamedExpr):
        return _may_be(node.value, routes)
    return False


def _may_hold(node, routes) -> bool:
    """Could this expression be the route, or hold it in a tuple, a list, a set, a dict or a
    starred argument?"""
    if _may_be(node, routes):
        return True
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return any(_may_hold(e, routes) for e in node.elts)
    if isinstance(node, ast.Dict):
        return any(_may_hold(e, routes) for e in [*node.keys, *node.values] if e is not None)
    if isinstance(node, (ast.Starred, ast.IfExp, ast.BoolOp, ast.NamedExpr)):
        return any(_may_hold(c, routes) for c in ast.iter_child_nodes(node))
    return False


def _given_the_route(n, routes) -> list:
    """The names a statement gives the route to, or a value that may hold it: `r = route`,
    `r = route if x else None`, `(r := route)`, `pair = (route, 1)`, `for r in [route]`."""
    if isinstance(n, ast.Assign):
        targets, value = n.targets, n.value
    elif isinstance(n, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr)) and n.value is not None:
        targets, value = [n.target], n.value
    elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
        targets, value = [n.target], n.iter
    elif isinstance(n, ast.withitem) and n.optional_vars is not None:
        targets, value = [n.optional_vars], n.context_expr
    else:
        return []
    if not _may_hold(value, routes):
        return []
    return [t.id for target in targets for t in ast.walk(target)
            if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store)]


def _reach(mods: _Modules, path: Path, fn, routes: set, seen: set, out: dict) -> None:
    """Note in `out` each continue_ / fetch `fn` reaches, as (file, function, line), and
    each call handing the route (held in any of `routes`) to a function the check can't
    find. A function inside `fn` takes a route in its first parameter too (a factory's
    handler), and a name given the route holds it too (`r = route`). A route handed on
    inside a tuple, a list, a dict or a starred argument, or handed to a parameter, is
    reported (the check of the review's fixes, K1: only a bare name was followed, and
    anything else was neither followed nor reported)."""
    key = (path, id(fn), frozenset(routes))
    if key in seen:
        return
    seen.add(key)
    routes = set(routes)
    for inner in ast.walk(fn):
        if inner is not fn and isinstance(inner, _SCOPES):
            routes.add(_route_param(inner))
    routes.discard(None)
    grew = True
    while grew:
        grew = False
        for n in ast.walk(fn):
            for name in _given_the_route(n, routes):
                if name not in routes:
                    routes.add(name)
                    grew = True
    name = getattr(fn, "name", "<lambda>")
    chain = mods.chain_of(path, fn)
    where = mods.rel(path)
    decorators = [ast.unparse(d) for d in getattr(fn, "decorator_list", [])
                  if ast.unparse(d) not in ("staticmethod", "classmethod")]
    if decorators:
        out["unread"].add(f"{where}:{fn.lineno} {name} is decorated ({', '.join(decorators)}): the check "
                          "can't read where its decorator hands the route")
    for n in ast.walk(fn):
        if isinstance(n, ast.Attribute) and n.attr in PASSES_ON:
            out[n.attr].add((where, name, n.lineno))
        if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and n.value is not None \
                and _may_hold(n.value, routes):
            kept = [x for target in (n.targets if isinstance(n, ast.Assign) else [n.target])
                    for x in ast.walk(target)
                    if isinstance(x, (ast.Subscript, ast.Attribute)) and isinstance(x.ctx, ast.Store)]
            if kept:
                out["unread"].add(f"{where}:{n.lineno} {ast.unparse(kept[0])} keeps the route where the check "
                                  "can't follow it")
        if not isinstance(n, ast.Call):
            continue
        starred = next((i for i, a in enumerate(n.args) if isinstance(a, ast.Starred)), len(n.args))
        positions = [i for i, a in enumerate(n.args[:starred]) if _may_be(a, routes)]
        keywords = {k.arg for k in n.keywords if k.arg and _may_be(k.value, routes)}
        hidden = ([a for i, a in enumerate(n.args) if i not in positions and _may_hold(a, routes)]
                  + [k.value for k in n.keywords if k.arg not in keywords and _may_hold(k.value, routes)])
        if not (positions or keywords or hidden):
            continue
        if isinstance(n.func, ast.Name) and n.func.id in HARMLESS:
            continue
        if hidden:
            out["unread"].add(f"{where}:{n.lineno} {ast.unparse(n.func)}(...) gets the route inside a tuple, "
                              "a list, a dict or a starred argument")
            continue
        targets, why = _function_of(mods, path, n.func, chain, "function")
        if not targets:
            out["unread"].add(f"{where}:{n.lineno} {ast.unparse(n.func)}(...) gets the route: {why}")
            continue
        for tpath, d in targets:
            params = _params(d)
            if params and params[0] in ("self", "cls") and isinstance(n.func, ast.Attribute):
                params = params[1:]
            names = {params[i] for i in positions if i < len(params)} | keywords
            if d.args.vararg is not None and any(i >= len(params) for i in positions):
                names.add(d.args.vararg.arg)        # past the named parameters: in *args (B6)
            if d.args.kwarg is not None and keywords - set(params):
                names.add(d.args.kwarg.arg)
            _reach(mods, tpath, d, names or set(params), seen, out)


def _read_handler(mods: _Modules, path: Path, handler, out: dict, chain=()) -> None:
    """What a route's handler reaches (see _reach); a handler it can't find is unread.
    `chain` holds the functions the route call sits in, outermost first."""
    chain = list(chain)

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
        targets, why = _function_of(mods, path, handler, chain, "handler")
        if not targets:
            unread(why)
        for tpath, d in targets or []:
            _reach(mods, tpath, d, {_route_param(d)}, set(), out)
    elif isinstance(handler, ast.Call):
        if _name_of(handler.func) == "partial" and handler.args:
            # functools.partial(h, ...): h gets the route in a parameter the partial doesn't bind.
            targets, why = _function_of(mods, path, handler.args[0], chain, "function this partial wraps")
            if not targets:
                unread(why)
            for tpath, d in targets or []:
                _reach(mods, tpath, d, set(_params(d)) - {"self", "cls"}, set(), out)
            own_attributes(handler.args[1:] + [k.value for k in handler.keywords])
        else:
            # A factory: the handler it makes is a function inside it.
            targets, why = _function_of(mods, path, handler.func, chain, "function that makes this handler")
            if not targets:
                unread(why)
            for tpath, d in targets or []:
                _reach(mods, tpath, d, set(), set(), out)
            own_attributes(handler.args + [k.value for k in handler.keywords])
    else:
        unread("the check can't read this handler")


def _route_sites(base_url: str, root: Path = TESTS):
    """(file, line, pattern text, handler text, what it reaches) for every route that
    could catch the buffer's URL; what it reaches is {'continue_', 'fetch', 'unread'}. A
    route call whose arguments are starred is a site the check can't read."""
    mods = _Modules(root)
    sites = []
    for path, (tree, _defs, _imported) in mods.mods.items():
        if not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "route"
                   for n in ast.walk(tree)):
            continue
        for n, chain in mods.scopes(path)[1]:
            if not (isinstance(n.func, ast.Attribute) and n.func.attr == "route"):
                continue
            out = {"continue_": set(), "fetch": set(), "unread": set()}
            if any(isinstance(a, ast.Starred) for a in n.args) or any(k.arg is None for k in n.keywords):
                out["unread"].add("the check can't read a route call's starred arguments")
                sites.append((mods.rel(path), n.lineno, ", ".join(ast.unparse(a) for a in n.args), "...", out))
                continue
            named = {k.arg: k.value for k in n.keywords if k.arg}
            pattern = n.args[0] if n.args else named.get("url")
            handler = n.args[1] if len(n.args) > 1 else named.get("handler")
            if pattern is None or handler is None:
                continue    # a Flask app.route decorator, not a browser route
            if not _may_catch_buffer(pattern, _visible_strings(tree, chain), base_url):
                continue
            _read_handler(mods, path, handler, out, chain)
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

    def passes(out):
        return {c for c in out["continue_"] if (c[0], c[1]) not in ALLOWED_PASSES}
    bad = [f"{f}:{line}  .route({pat}, {h}) reaches continue_() at "
           + ", ".join(f"{cf}:{cl} ({cfn})" for cf, cfn, cl in sorted(passes(out)))
           for f, line, pat, h, out in sites if passes(out)]
    used = {(c[0], c[1]) for *_rest, out in sites for c in out["continue_"]}
    assert not set(ALLOWED_PASSES) - used, (
        f"ALLOWED_PASSES lists passes no route reaches any more: {sorted(set(ALLOWED_PASSES) - used)}")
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
        "whether they pass a request to dev past the page's own buffer. Hand it, by itself "
        "(never inside a tuple, a list, a dict or a starred argument), only to a function the "
        "file defines or imports from a test module, or to a method of self, never to a "
        "parameter or another object's method; or teach the check:\n  "
        + "\n  ".join(unread))


def test_the_check_reads_what_it_must(base_url_of_run):
    """The source check's reading of a pattern, on made-up sources, against Playwright's
    own matcher: a catch-all glob, an api glob, the buffer's own path, relative globs,
    a '*' inside braces and the host in capitals could catch the buffer (each but the
    first three read as unable to before Group 68's review, D3); another path, a regex
    for another path, a predicate testing for another path, a query string and the path
    in capitals can't; a pattern it can't read could. A regex with re.I, or with flags it
    can't read, could, and the same regex without the flag can't (the check of its fixes,
    K1: the flags were dropped)."""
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
page.route(re.compile(r"/API/STATE/BUFFER", re.I), d)
page.route(re.compile(r"/API/STATE/BUFFER", flags=re.IGNORECASE | re.M), d)
page.route(re.compile(r"/API/STATE/BUFFER"), d)
page.route(re.compile(r"/api/state/buffer", FLAGS), d)
""")
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "route"]
    calls.sort(key=lambda n: n.lineno)
    got = [_may_catch_buffer(c.args[0], {}, base_url_of_run) for c in calls]
    assert got == [True] * 7 + [False] * 5 + [True] + [True, True, False, True], list(zip([ast.unparse(c.args[0]) for c in calls], got))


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


MADE_UP_SHAPES = '''
held = []


def passes_on(route):
    route.continue_()


def answers(route):
    route.fulfill(body="[]")


def recorder(fn):
    def wrapped(*args, **kw):
        return fn(*args, **kw)
    return wrapped


def passing(fn):
    def inner(route):
        route.continue_()
    return inner


@passing
def decorated(route):
    return False


def other(route):
    route.continue_()


def helper(*args):
    other(*args)


def hands_to_a_varargs_helper(route):
    helper(route)


def stores_in_a_slot(route):
    held[0] = route


def test_shapes(page):
    page.route("**/*", recorder(passes_on))
    page.route("**/*", decorated)
    page.route("**/*", hands_to_a_varargs_helper)
    page.route("**/*", stores_in_a_slot)
    page.route(handler=answers, url="**/api/locations")
    page.route(url="**/api/locations", handler=answers)
    page.route(handler=answers, url="**/*")
'''


def test_the_check_reports_a_route_handed_on_where_it_cant_follow(tmp_path, base_url_of_run):
    """The end check of Group 68 (B6): a recording wrapper whose inner function takes the
    route in *args and passes it on with fn(*args, **kw), a decorated handler, a helper
    that takes the route in *args, and a route kept in a slot (held[0] = route) each read
    as a pass; each is reported now, as a list's append was. A route call written with
    handler= before url= read its handler as the pattern, and a correct route as one the
    check can't read; both keywords are read by name now. RED on e4e4d5c9: the four read
    as passes, and the keyword calls as unread sites."""
    (tmp_path / "test_made_up_shapes.py").write_text(MADE_UP_SHAPES, encoding="utf-8")
    sites = {(f, line): out for f, line, _pat, _h, out in _route_sites(base_url_of_run, tmp_path)}

    def at(line_text):
        line = MADE_UP_SHAPES.splitlines().index(line_text) + 1
        return sites.get(("test_made_up_shapes.py", line))

    def passes(out):
        return {kind for kind in ("continue_", "fetch") if out[kind]}, bool(out["unread"])

    for line in ('    page.route("**/*", recorder(passes_on))', '    page.route("**/*", decorated)',
                 '    page.route("**/*", hands_to_a_varargs_helper)', '    page.route("**/*", stores_in_a_slot)'):
        out = at(line)
        assert out is not None and passes(out) == (set(), True), f"{line}: {out}"
    assert any("is decorated" in u for u in at('    page.route("**/*", decorated)')["unread"])
    assert any("keeps the route" in u for u in at('    page.route("**/*", stores_in_a_slot)')["unread"])
    assert at('    page.route(handler=answers, url="**/api/locations")') is None
    assert at('    page.route(url="**/api/locations", handler=answers)') is None
    assert passes(at('    page.route(handler=answers, url="**/*")')) == (set(), False)


MADE_UP_BACKEND = '''
def handler(route):
    route.continue_()


def handle(route):
    route.continue_()


def process(route):
    route.continue_()
'''

MADE_UP_NAMES = '''
import re
import backend_mod
import backend_mod as be


def handler(route):
    route.fallback()


def handle(route):
    route.fallback()


def _route_all(page, pattern):
    page.route(pattern, lambda r: r.continue_())


def elsewhere():
    pattern = "**/api/locations"
    return pattern


def _install(page, handle):
    page.route("**/*", handle)


def _later(route, then):
    route.continue_()


def hands_on_if(route):
    _later(route if route else None, 1)


def hands_on_in_a_keyword_if(route):
    _later(then=1, route=route if route else None)


def hands_on_renamed(route):
    r = route
    _later(r, 1)


def hands_on_in_a_tuple(route):
    _later(*(route, 1))


def hands_on_in_a_list(route):
    _later([route], 1)


def hands_on_through_a_module(route):
    be.process(route)


page.route(re.compile(r"/API/STATE/BUFFER", re.I), lambda r: r.continue_())
page.route(re.compile(r"/API/STATE/BUFFER"), lambda r: r.continue_())
page.route("**/*", be.handle)
page.route("**/*", backend_mod.handler)
page.route("**/*", handler)
page.route("**/*", hands_on_if)
page.route("**/*", hands_on_in_a_keyword_if)
page.route("**/*", hands_on_renamed)
page.route("**/*", hands_on_in_a_tuple)
page.route("**/*", hands_on_in_a_list)
page.route("**/*", hands_on_through_a_module)
page.route(*SPEC)
'''


def test_the_check_reads_each_name_where_its_route_call_reads_it(tmp_path, base_url_of_run):
    """A pattern that is a helper's parameter could be any pattern, whatever another
    function names the same; a compiled regex is matched with its flags; `be.handle` and
    `backend_mod.handler` are that module's functions, never the file's own of the same
    name; a handler that is a parameter is unread; a route handed on as `route if x else
    None` (as a keyword too) or through `r = route` is followed; one handed on inside a
    tuple, a list or a starred argument is unread, as is `.route(*SPEC)` (the check of the
    review's fixes, K1: each of these but the two controls read as passing before)."""
    (tmp_path / "backend_mod.py").write_text(MADE_UP_BACKEND, encoding="utf-8")
    (tmp_path / "test_made_up_names.py").write_text(MADE_UP_NAMES, encoding="utf-8")
    sites = {(f, line): out for f, line, _pat, _h, out in _route_sites(base_url_of_run, tmp_path)}

    def at(line_text):
        out = sites.get(("test_made_up_names.py", MADE_UP_NAMES.splitlines().index(line_text) + 1))
        return None if out is None else ({k for k in ("continue_", "fetch") if out[k]}, bool(out["unread"]))

    passes_on, unread, nothing = ({"continue_"}, False), (set(), True), (set(), False)
    want = {
        '    page.route(pattern, lambda r: r.continue_())': passes_on,
        '    page.route("**/*", handle)': unread,
        'page.route(re.compile(r"/API/STATE/BUFFER", re.I), lambda r: r.continue_())': passes_on,
        'page.route(re.compile(r"/API/STATE/BUFFER"), lambda r: r.continue_())': None,
        'page.route("**/*", be.handle)': passes_on,
        'page.route("**/*", backend_mod.handler)': passes_on,
        'page.route("**/*", handler)': nothing,
        'page.route("**/*", hands_on_if)': passes_on,
        'page.route("**/*", hands_on_in_a_keyword_if)': passes_on,
        'page.route("**/*", hands_on_renamed)': passes_on,
        'page.route("**/*", hands_on_in_a_tuple)': unread,
        'page.route("**/*", hands_on_in_a_list)': unread,
        'page.route("**/*", hands_on_through_a_module)': passes_on,
        'page.route(*SPEC)': unread,
    }
    got = {text: at(text) for text in want}
    assert got == want, "\n".join(f"{text}: {got[text]}, not {want[text]}" for text in want if got[text] != want[text])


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


def _address_text(node):
    """The text of an address a test puts together, each part it can't read as '**', one
    reading a line: _strings_of's, or the pieces of a urljoin, a str.join of a list or
    tuple written there or a posixpath / os.path join, joined (the end check of Group 68,
    B7: a path split across a urljoin's two pieces was never seen). A urljoin is read both
    as its pieces glued with '/' and as urljoin resolves them, and every reading with runs
    of '/' made one, and again with its dot segments resolved, as Werkzeug reads a path
    (the check of the end check's fixes, N8: a base whose last segment urljoin replaces, a
    `./` or `../` piece, and a doubled slash, which Werkzeug redirects to the merged path
    and a POST follows, each read as another path). None when it reads none of them."""
    readings = _address_readings(node)
    return None if readings is None else "\n".join(readings)


def _path_readings(text):
    """`text` with runs of '/' made one, and again with its dot segments resolved."""
    flat = re.sub(r"/{2,}", "/", text)
    return list(dict.fromkeys([flat, posixpath.normpath(flat)])) if flat else [flat]


def _address_readings(node):
    text = _strings_of(node, {})
    if text is not None:
        return _path_readings(text)
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None

    def pieces(n):
        return _address_readings(n) or ["**"]
    if name == "urljoin" and len(node.args) >= 2:
        joined = [j for a in pieces(node.args[0]) for b in pieces(node.args[1]) for j in (a + "/" + b, urljoin(a, b))]
    elif (name == "join" and isinstance(func, ast.Attribute) and isinstance(func.value, ast.Constant)
          and isinstance(func.value.value, str)):
        seq = node.args[0] if node.args else None
        if not isinstance(seq, (ast.List, ast.Tuple)):
            return None
        joined = [func.value.value.join(p) for p in itertools.product(*(pieces(e) for e in seq.elts))]
    elif name == "join" and isinstance(func, ast.Attribute) and ast.unparse(func.value) in ("posixpath", "os.path"):
        joined = ["/".join(p) for p in itertools.product(*(pieces(a) for a in node.args))]
    else:
        return None
    return list(dict.fromkeys(r for j in joined for r in _path_readings(j)))


def _clear_sites(root: Path, skip=()):
    """(each place a test file names /api/buffer/clear, the ALLOWED_BUFFER_CLEARS keys
    used). An address is read whole however it is put together: a relative path, a
    `+` of pieces, an f-string, one piece of a urljoin (the check of the review's
    fixes, K2: only a literal holding '/api/buffer/clear' was seen), or a join's pieces
    (_address_text, B7)."""
    found, used = [], set()
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or path.name in skip:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        owner, docs = _enclosing_functions(tree), _docstrings(tree)
        hits = [n for n in ast.walk(tree)
                if isinstance(n, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.Call)) and id(n) not in docs
                and "api/buffer/clear" in (_address_text(n) or "")]
        inside = {id(c) for h in hits for c in ast.walk(h) if c is not h}
        for n in hits:
            if id(n) in inside:
                continue
            key = (path.relative_to(root).as_posix(), owner.get(n))
            if key in ALLOWED_BUFFER_CLEARS:
                used.add(key)
            else:
                found.append(f"{key[0]}:{n.lineno} (in {key[1] or 'the module'})")
    return found, used


def test_no_test_clears_devs_buffer():
    """A test that names /api/buffer/clear could post it to dev's FCC, which empties the
    buffer every dashboard on dev shares (D1: clean_buffer did, before four unmarked
    tests). No test may, marked shared_buffer or not: such a test leaves dev's buffer as
    it found it. Only the places in ALLOWED_BUFFER_CLEARS name it, each saying why it
    never reaches dev."""
    found, used = _clear_sites(TESTS, skip=(Path(__file__).name,))
    assert not found, (
        "These name /api/buffer/clear, which empties dev's shared scan buffer when it reaches "
        "dev's FCC. A browser test's page has a buffer of its own that starts empty "
        "(conftest's context fixture); a test of the route itself uses the app's test "
        "client. Take it out, or list it in ALLOWED_BUFFER_CLEARS with why it never reaches "
        "dev:\n  " + "\n  ".join(found))
    stale = sorted(set(ALLOWED_BUFFER_CLEARS) - used)
    assert not stale, f"ALLOWED_BUFFER_CLEARS lists places that no longer name the route: {stale}"


MADE_UP_CLEARS = '''
from urllib.parse import urljoin


def test_relative(page):
    page.request.post("api/buffer/clear")


def test_joined(base):
    requests.post(urljoin(base + "/", "api/buffer/clear"))


def test_split(base):
    requests.post(base + "/api/buf" + "fer/clear")


def test_formatted(base):
    requests.post(f"{base}/api/buffer/clear")


def test_plain(base):
    requests.post(base + "/api/buffer/clear")


def test_split_across_urljoin(base):
    requests.post(urljoin(base + "/api/buffer/", "clear"))


def test_joined_pieces(base):
    requests.post(base + "/".join(["", "api", "buffer", "clear"]))


def test_path_joined(base):
    requests.post(base + posixpath.join("/api", "buffer", "clear"))


def test_urljoin_last_segment(base):
    requests.post(urljoin(base + "/api/buffer/x", "clear"))


def test_urljoin_dot(base):
    requests.post(urljoin(base + "/api/buffer/", "./clear"))


def test_urljoin_dotdot(base):
    requests.post(urljoin(base + "/api/state/", "../buffer/clear"))


def test_doubled_slash(base):
    requests.post(base + "/api/" + "/buffer/clear")


def test_another_route(base):
    requests.post(base + "/api/buffer_clear_log")
'''


def test_the_clear_check_reads_an_address_however_it_is_put_together(tmp_path):
    """A relative path, a piece of a urljoin, a `+` that splits the words and an f-string
    are each the clear route, named once; another route isn't (the check of the review's
    fixes, K2: only the f-string and the plain literal were seen). So is a path split
    across a urljoin's two pieces, a str.join's or a posixpath.join's (the end check of
    Group 68, B7: none of the three was seen)."""
    (tmp_path / "test_made_up_clears.py").write_text(MADE_UP_CLEARS, encoding="utf-8")
    found, _used = _clear_sites(tmp_path)
    assert sorted(found) == sorted(
        f"test_made_up_clears.py:{MADE_UP_CLEARS.splitlines().index(line) + 1} (in {name})"
        for name, line in (
            ("test_relative", '    page.request.post("api/buffer/clear")'),
            ("test_joined", '    requests.post(urljoin(base + "/", "api/buffer/clear"))'),
            ("test_split", '    requests.post(base + "/api/buf" + "fer/clear")'),
            ("test_formatted", '    requests.post(f"{base}/api/buffer/clear")'),
            ("test_plain", '    requests.post(base + "/api/buffer/clear")'),
            ("test_split_across_urljoin", '    requests.post(urljoin(base + "/api/buffer/", "clear"))'),
            ("test_joined_pieces", '    requests.post(base + "/".join(["", "api", "buffer", "clear"]))'),
            ("test_path_joined", '    requests.post(base + posixpath.join("/api", "buffer", "clear"))'),
            ("test_urljoin_last_segment", '    requests.post(urljoin(base + "/api/buffer/x", "clear"))'),
            ("test_urljoin_dot", '    requests.post(urljoin(base + "/api/buffer/", "./clear"))'),
            ("test_urljoin_dotdot", '    requests.post(urljoin(base + "/api/state/", "../buffer/clear"))'),
            ("test_doubled_slash", '    requests.post(base + "/api/" + "/buffer/clear")'))), found


def test_the_address_reader_resolves_a_urljoin_and_dot_segments():
    """The check of the end check's fixes (N8): a urljoin was read as its two pieces
    glued with '/', so a base whose last segment urljoin replaces, or a `./` or `../`
    piece, read as another path; a doubled slash, which Werkzeug answers with a redirect to
    the merged path that a POST follows, read as written. Each reading now has its dot
    segments resolved, and a urljoin is read as urljoin resolves it too."""
    def reads(src):
        return _address_text(ast.parse(src, mode="eval").body) or ""
    for src in ('urljoin(base + "/api/state/x", "buffer")', 'urljoin(base + "/api/state/x/", "../buffer")',
                'base + "/api//state/./buffer"'):
        assert "api/state/buffer" in reads(src), (src, reads(src))
    assert "api/state/buffer" not in reads('urljoin(base + "/api/state/", "../buffer_log")')


_SHARED_MARK = re.compile(r"\bmark\.shared_buffer\b")


def _post_sites(root: Path):
    """(each POST a test file sends to /api/state/buffer from code no shared_buffer mark
    covers, the ALLOWED_BUFFER_POSTS keys used). A POST is `.post(url)`, `.request("POST",
    url)` (requests' or a session's, the method in any case) or `.fetch(url,
    method="POST")` (Playwright's), its address read by _address_text (the end check of
    Group 68, B7: only `.post()` with an address it read whole was seen). A mark covers its
    test, its class's tests, or the whole module (`pytestmark`)."""
    found, used = [], set()
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        whole_module = any(
            isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in n.targets)
            and _SHARED_MARK.search(ast.unparse(n.value)) for n in tree.body)
        covered = {id(inner) for n in ast.walk(tree) if isinstance(n, (*_DEFS, ast.ClassDef))
                   and any(_SHARED_MARK.search(ast.unparse(d)) for d in n.decorator_list)
                   for inner in ast.walk(n)}
        for n, chain in _scope_chains(tree)[1]:
            if not isinstance(n.func, ast.Attribute) or n.func.attr not in ("post", "request", "fetch"):
                continue
            keyword = {k.arg: k.value for k in n.keywords if k.arg}
            args = list(n.args)
            if n.func.attr == "request":
                method = args.pop(0) if args else keyword.get("method")
            else:
                method = keyword.get("method") if n.func.attr == "fetch" else ast.Constant("POST")
            if not (isinstance(method, ast.Constant) and isinstance(method.value, str)
                    and method.value.upper() == "POST"):
                continue
            url = args[0] if args else keyword.get("url", keyword.get("url_or_request"))
            if url is None or "api/state/buffer" not in (_address_text(url) or ""):
                continue
            defs = [f for f in chain if isinstance(f, _DEFS)]
            key = (path.relative_to(root).as_posix(), defs[-1].name if defs else None)
            if key in ALLOWED_BUFFER_POSTS:
                used.add(key)
            elif not (whole_module or id(n) in covered):
                found.append(f"{key[0]}:{n.lineno} (in {key[1] or 'the module'})")
    return found, used


def test_no_unmarked_test_posts_devs_buffer():
    """A POST of /api/state/buffer replaces the buffer every dashboard on dev shares, as
    /api/buffer/clear empties it. A test may send one only when it is marked shared_buffer
    (it reads dev's buffer first and puts it back), or where ALLOWED_BUFFER_POSTS says why
    it never reaches dev (the check of the review's fixes, K2)."""
    found, used = _post_sites(TESTS)
    assert not found, (
        "These post /api/state/buffer from a test that isn't marked shared_buffer, which "
        "replaces dev's shared scan buffer when it reaches dev's FCC. Mark the test "
        "@pytest.mark.shared_buffer and have it put dev's buffer back as it found it, or "
        "list it in ALLOWED_BUFFER_POSTS with why it never reaches dev:\n  " + "\n  ".join(found))
    stale = sorted(set(ALLOWED_BUFFER_POSTS) - used)
    assert not stale, f"ALLOWED_BUFFER_POSTS lists places that no longer post the buffer: {stale}"


MADE_UP_POSTS = '''
import pytest
import requests


def test_unmarked(base):
    requests.post(f"{base}/api/state/buffer", json={"buffer": []})


def test_unmarked_page(page):
    page.request.post("api/state/buffer", data={"buffer": []})


@pytest.mark.shared_buffer
def test_marked(base):
    requests.post(f"{base}/api/state/buffer", json={"buffer": []})


def test_reads(base):
    requests.get(f"{base}/api/state/buffer")


@pytest.mark.shared_buffer
class TestMarked:
    def test_in_a_marked_class(self, base):
        requests.post(base + "/api/state/buffer", json={"buffer": []})


def test_request_post(base):
    requests.request("POST", base + "/api/state/buffer", json={"buffer": []})


def test_session_request(session, base):
    session.request(method="post", url=f"{base}/api/state/buffer")


def test_fetch_post(page):
    page.request.fetch("api/state/buffer", method="POST", data={"buffer": []})


def test_urljoin_post(base):
    requests.post(urljoin(base, "/api/state/buffer"), json={"buffer": []})


def test_request_get(base):
    requests.request("GET", base + "/api/state/buffer")
'''


def test_the_post_check_sees_an_unmarked_post_only(tmp_path):
    """The unmarked posts are seen, sent by .post(), by .request("POST", ...) (requests or a
    session's), by .fetch(..., method="POST") and to a urljoin's address; a marked test's,
    a read (.get(), or .request("GET", ...)) and a marked class's test's aren't (the end
    check of Group 68, B7: only .post() with an address it read whole was seen)."""
    (tmp_path / "test_made_up_posts.py").write_text(MADE_UP_POSTS, encoding="utf-8")
    found, _used = _post_sites(tmp_path)
    assert sorted(f.split(" (in ")[1].rstrip(")") for f in found) == sorted([
        "test_unmarked", "test_unmarked_page", "test_request_post", "test_session_request",
        "test_fetch_post", "test_urljoin_post"]), found


_LOADS = ("goto", "reload", "go_back", "go_forward")


def _makes_its_own_context(mods: _Modules, path: Path, call, chain) -> bool:
    """A call that makes a browser context or page conftest's context fixture never saw:
    `<browser>.new_context()`, pytest-playwright's `new_context` fixture called by its
    name, `launch_persistent_context()`, and `new_page()` on a browser (a name ending in
    browser, chromium, firefox or webkit); never `_isolated_chromium`'s, whose browser
    reaches no network (the check of the review's fixes, K2: only `.new_context()` was
    seen)."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id == "new_context" and not _named_defs(mods, path, "new_context", chain)
    if not isinstance(func, ast.Attribute):
        return False
    receiver = func.value
    if isinstance(receiver, ast.Name) and receiver.id == "_isolated_chromium":
        return False
    if func.attr in ("new_context", "launch_persistent_context"):
        return True
    last = (receiver.id if isinstance(receiver, ast.Name)
            else receiver.attr if isinstance(receiver, ast.Attribute) else "").lower()
    return func.attr == "new_page" and last.endswith(("browser", "chromium", "firefox", "webkit"))


def _is_value(value, call) -> bool:
    return value is call or (isinstance(value, ast.Await) and value.value is call)


ROOT = "root"


def _holders(scope, call) -> dict:
    """The names (as written: `context`, `self.page`) a context or page made by `call` is
    held in within `scope`, each mapped to what it holds: ROOT for what `call` made, or the
    page of it the name holds (`_page_of`)."""
    held = {}
    for n in ast.walk(scope):
        if isinstance(n, ast.Assign) and _is_value(n.value, call):
            held.update((ast.unparse(t), ROOT) for t in n.targets)
        elif isinstance(n, (ast.AnnAssign, ast.NamedExpr)) and n.value is not None and _is_value(n.value, call):
            held[ast.unparse(n.target)] = ROOT
        elif isinstance(n, ast.withitem) and n.optional_vars is not None and _is_value(n.context_expr, call):
            held[ast.unparse(n.optional_vars)] = ROOT
    grew = True
    while grew:
        grew = False
        for n in ast.walk(scope):
            if not isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) or n.value is None:
                continue
            page = _page_of(n.value, held)
            if page is None:
                continue
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                if ast.unparse(t) not in held:
                    held[ast.unparse(t)] = page
                    grew = True
    return held


def _page_of(node, held):
    """The page of what `call` made that `node` is, or None: a `new_page()` on a name that
    holds it (each call its own page, named by where it is), or one of its `.pages` (a
    persistent context's own page: the end check of Group 68, B5), by its index as
    written. A name of `held` gives what it holds."""
    node = node.value if isinstance(node, ast.Await) else node
    text = ast.unparse(node)
    if text in held:
        return held[text]
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "new_page"
            and held.get(ast.unparse(node.func.value)) == ROOT):
        return ("new_page", node.lineno, node.col_offset)
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "pages"
            and held.get(ast.unparse(node.value.value)) == ROOT):
        return ("pages", ast.unparse(node.slice))
    return None


def _aborts_every_request(call) -> bool:
    """`<x>.route("**/*", lambda route: route.abort())`, with no keyword: nothing it is put
    on reaches the network. One with `times=` stops only that many requests (the check of
    the end check's fixes, N6: `times=1` read as owning the page)."""
    if not (isinstance(call.func, ast.Attribute) and call.func.attr == "route" and len(call.args) == 2
            and not call.keywords):
        return False
    pattern, handler = call.args
    if not (isinstance(pattern, ast.Constant) and pattern.value == "**/*" and isinstance(handler, ast.Lambda)):
        return False
    params = [a.arg for a in handler.args.args]
    body = handler.body
    return (len(params) == 1 and isinstance(body, ast.Call) and not body.args and not body.keywords
            and isinstance(body.func, ast.Attribute) and body.func.attr == "abort"
            and isinstance(body.func.value, ast.Name) and body.func.value.id == params[0])


def _loads_through(mods: _Modules, path: Path, call, chain, held) -> bool:
    """Whether a function handed one of `held` loads a page on it, one call deep (a
    helper such as `_dashboard(page, base_url)`)."""
    targets, _why = _function_of(mods, path, call.func, chain, "function")
    for _tpath, d in targets or []:
        params = _params(d)
        if params and params[0] in ("self", "cls") and isinstance(call.func, ast.Attribute):
            params = params[1:]
        names = {params[i] for i, a in enumerate(call.args) if i < len(params) and ast.unparse(a) in held}
        names |= {k.arg for k in call.keywords if k.arg and ast.unparse(k.value) in held}
        for n in ast.walk(d):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in _LOADS
                    and isinstance(n.func.value, ast.Name) and n.func.value.id in names):
                return True
    return False


def _context_refusal(mods: _Modules, path: Path, call, chain):
    """Why a context or page `call` makes could read dev's buffer, or None. The function
    that makes it owns each page of it before that page loads (goto, reload, back,
    forward, or a helper handed one that does), and owns every page it names, loaded or
    not: `own_the_buffer` on the page, or on the context, which owns all of its pages,
    or an abort of every request put on either (the check of the review's fixes, K2:
    `own_the_buffer(` anywhere in the function was enough, late or on another page; the
    end check, B5: an abort anywhere in it was enough, on the fixture's page or after the
    load, owning one page owned its siblings, and a persistent context's own page,
    `context.pages[0]`, was no page of it)."""
    scope = chain[-1] if chain else mods.mods[path][0]
    held = _holders(scope, call)
    if not held:
        return "nothing holds what it makes, so nothing owns its buffer"
    owns, loads = [], []
    for n in ast.walk(scope):
        if not isinstance(n, ast.Call):
            continue
        at = (n.lineno, n.col_offset)
        if _name_of(n.func) == "own_the_buffer" and n.args:
            what = _page_of(n.args[0], held)
            if what is not None:
                owns.append((at, what))
        elif _aborts_every_request(n):
            what = _page_of(n.func.value, held)
            if what is not None:
                owns.append((at, what))
        elif isinstance(n.func, ast.Attribute) and n.func.attr in _LOADS:
            what = _page_of(n.func.value, held)
            if what is not None:
                loads.append((at, what))
        else:
            handed = {ast.unparse(a): _page_of(a, held) for a in [*n.args, *(k.value for k in n.keywords)]}
            handed = {k: v for k, v in handed.items() if v is not None}
            if handed and _loads_through(mods, path, n, chain, handed):
                loads.extend((at, what) for what in handed.values())

    def owned_by(what, before=None):
        return min((at for at, o in owns if (o == what or o == ROOT) and (before is None or at < before)),
                   default=None)

    if not owns:
        return "it never calls own_the_buffer on it, or on a page made from it"
    for at, what in sorted(loads):
        if owned_by(what, before=at) is None:
            first = owned_by(what)
            return (f"it loads a page (line {at[0]}) before own_the_buffer on that page or its context"
                    + (f" (line {first[0]})" if first else " (never)"))
    root_is_page = isinstance(call.func, ast.Attribute) and call.func.attr == "new_page"
    unowned = sorted(name for name, what in held.items()
                     if (what != ROOT or root_is_page) and owned_by(what) is None)
    if unowned:
        return (f"it never calls own_the_buffer on {', '.join(unowned)} (a page made from it), "
                f"or on its context")
    return None


def _context_sites(root: Path = TESTS) -> list:
    """Each context or page a test makes itself that could read dev's buffer, and why."""
    mods = _Modules(root)
    bad = []
    for path, (tree, _defs, _imported) in mods.mods.items():
        if not any(isinstance(n, ast.Call) and _name_of(n.func) in ("new_context", "launch_persistent_context",
                                                                     "new_page") for n in ast.walk(tree)):
            continue
        for n, chain in mods.scopes(path)[1]:
            if not _makes_its_own_context(mods, path, n, chain):
                continue
            why = _context_refusal(mods, path, n, chain)
            if why:
                owner = next((f.name for f in reversed(chain) if isinstance(f, _DEFS)), None)
                bad.append(f"{mods.rel(path)}:{n.lineno} (in {owner or 'the module'}): {why}")
    return bad


def test_every_context_a_test_makes_owns_its_buffer_or_never_reaches_dev():
    """conftest's `context` fixture gives each page a buffer of its own; a context or page
    a test makes itself (browser.new_context, browser.new_page, the new_context fixture,
    launch_persistent_context) has none, so its dashboard read dev's shared buffer every
    2 s (critic Y2: `sharp`). The function that makes one calls conftest.own_the_buffer on
    it, or on a page made from it, before any of them loads a page; or aborts every
    request; or makes it from `_isolated_chromium`, whose browser has no route to any
    network."""
    bad = _context_sites()
    assert not bad, (
        "These browser contexts or pages are made by the test itself, so conftest's context "
        "fixture never gives their pages a buffer of their own, and a dashboard they load "
        "reads dev's shared buffer. Call conftest.own_the_buffer(page, []) on it, in the "
        "function that makes it and before its first page.goto (as "
        "test_audit_double_click_58_e2e.py's `board` does), or abort every request:\n  "
        + "\n  ".join(bad))


MADE_UP_CONTEXTS = '''
import conftest
from conftest import own_the_buffer


def _load(pg):
    pg.goto("/")


def test_new_page_on_the_browser(browser):
    page = browser.new_page()
    page.goto("/")


def test_the_new_context_fixture(new_context):
    context = new_context()
    page = context.new_page()
    page.goto("/")


def test_persistent(playwright, tmp_path):
    context = playwright.chromium.launch_persistent_context(tmp_path)
    context.pages[0].goto("/")


def test_owned_late(browser):
    context = browser.new_context()
    page = context.new_page()
    page.goto("/")
    own_the_buffer(page, [])


def test_owned_on_another_page(browser, page):
    context = browser.new_context()
    mine = context.new_page()
    own_the_buffer(page, [])
    mine.goto("/")


def test_owned_late_through_a_helper(browser):
    context = browser.new_context()
    page = context.new_page()
    _load(page)
    conftest.own_the_buffer(page, [])


def test_owned_after_an_unnamed_page_loads(browser):
    context = browser.new_context()
    context.new_page().goto("/")
    own_the_buffer(context, [])


def test_unnamed(browser):
    browser.new_context().new_page().goto("/")


def test_owned_first(browser):
    context = browser.new_context()
    page = context.new_page()
    conftest.own_the_buffer(page, [])
    _load(page)


def test_owned_on_the_context(browser):
    context = browser.new_context()
    own_the_buffer(context, [])
    context.new_page().goto("/")


def test_aborted(browser):
    context = browser.new_context()
    context.route("**/*", lambda route: route.abort())
    context.new_page().goto("/")


def test_isolated(_isolated_chromium):
    _isolated_chromium.new_context().new_page().goto("/")


def test_aborts_on_another_page(browser, page):
    page.route("**/*", lambda route: route.abort())
    context = browser.new_context()
    mine = context.new_page()
    mine.goto("/")


def test_aborts_after_the_load(browser):
    context = browser.new_context()
    context.new_page().goto("/")
    context.route("**/*", lambda route: route.abort())


def test_owns_a_sibling_page(browser):
    context = browser.new_context()
    first = context.new_page()
    second = context.new_page()
    own_the_buffer(first, [])
    second.goto("/")


def test_a_second_page_never_owned(browser):
    context = browser.new_context()
    first = context.new_page()
    second = context.new_page()
    own_the_buffer(first, [])
    _load(first)


def test_persistent_owned_late(playwright, tmp_path):
    context = playwright.chromium.launch_persistent_context(tmp_path)
    context.pages[0].goto("/")
    own_the_buffer(context, [])


def test_persistent_page_named_owned_late(playwright, tmp_path):
    context = playwright.chromium.launch_persistent_context(tmp_path)
    page = context.pages[0]
    page.goto("/")
    own_the_buffer(context, [])


def test_owns_each_page(browser):
    context = browser.new_context()
    first = context.new_page()
    second = context.new_page()
    own_the_buffer(first, [])
    own_the_buffer(second, [])
    first.goto("/")
    _load(second)


def test_persistent_owned_first(playwright, tmp_path):
    context = playwright.chromium.launch_persistent_context(tmp_path)
    own_the_buffer(context, [])
    page = context.pages[0]
    page.goto("/")
    context.pages[0].reload()


def test_aborted_page(browser):
    page = browser.new_page()
    page.route("**/*", lambda route: route.abort())
    page.goto("/")


def test_aborted_once(browser):
    page = browser.new_page()
    page.route("**/*", lambda route: route.abort(), times=1)
    page.goto("/")
'''


def test_the_context_check_sees_every_way_a_test_makes_one(tmp_path):
    """A page from the browser, the new_context fixture, a persistent context, one owned
    after its page loads (itself, through a helper, or an unnamed page of it), one owned
    on another page and one nothing holds are each seen; one owned before its first load,
    on its page or on itself, one that aborts every request and an isolated one aren't
    (the check of the review's fixes, K2: only the unnamed one was seen).

    The end check of Group 68 (B5): an abort counts as owning only what it is put on,
    before a load (one on the fixture's page, or put on the context after its page
    loaded, passed); owning a page owns that page alone (a sibling loaded unowned, or
    never owned, passed); and a persistent context's own page (`context.pages[0]`, held
    in a name or not) is one of its pages (loaded before the context was owned, it
    passed)."""
    (tmp_path / "test_made_up_contexts.py").write_text(MADE_UP_CONTEXTS, encoding="utf-8")
    flagged = sorted({b.split(" (in ")[1].split(")")[0] for b in _context_sites(tmp_path)})
    assert flagged == sorted([
        "test_new_page_on_the_browser", "test_the_new_context_fixture", "test_persistent",
        "test_owned_late", "test_owned_on_another_page", "test_owned_late_through_a_helper",
        "test_owned_after_an_unnamed_page_loads", "test_unnamed",
        "test_aborts_on_another_page", "test_aborts_after_the_load", "test_owns_a_sibling_page",
        "test_a_second_page_never_owned", "test_persistent_owned_late",
        "test_persistent_page_named_owned_late", "test_aborted_once"]), _context_sites(tmp_path)


_REFUSED = [
    # (method, address, the test marked shared_buffer, refused)
    ("POST", "http://localhost:8000/api/buffer/clear", False, True),
    ("POST", "http://localhost:8000/api/buffer/clear", True, True),
    ("POST", "http://localhost:8000/api/state/buffer", False, True),
    ("POST", "http://localhost:8000/api/state/buffer", True, False),
    ("GET", "http://localhost:8000/api/state/buffer", False, False),
    ("post", "http://127.0.0.1:8000//api//state/./buffer/", False, True),
    ("POST", "http://localhost:8000/api/state/x/../buffer", False, True),
    ("POST", "http://localhost:8000/api%2Fbuffer%2Fclear", False, True),
    ("POST", "http://dev-box.lan:8000/API/Buffer/Clear", False, True),
    ("POST", "http://localhost:80%30/api/buffer/clear", False, True),
    ("POST", "/api/buffer/clear", False, True),
    ("POST", "http://localhost:8100/api/buffer/clear", False, False),
    ("POST", "http://localhost:8000/api/buffer/clear_log", False, False),
    ("POST", "http://localhost:8000/api/state/buffers", False, False),
]


@pytest.mark.parametrize("method, url, marked, refused", _REFUSED)
def test_what_conftest_reads_as_a_write_of_devs_buffer(method, url, marked, refused):
    """The check of the end check's fixes (N8): the source check reads only an address a
    test writes out, so conftest also judges each request as it goes: anything to
    /api/buffer/clear, and a POST of /api/state/buffer from a test not marked
    shared_buffer, at this run's FCC port on any host (or a relative address, or one whose
    host or port can't be read), the path read as Werkzeug reads it."""
    class Item:
        def get_closest_marker(self, name):
            return object() if marked and name == "shared_buffer" else None

    assert bool(conftest.devs_buffer_write(method, url, Item())) is refused
    assert conftest.devs_buffer_write(method, url, None) is None, "outside a test, nothing is refused"


def test_conftest_refuses_a_buffer_write_unsent(isolated_page):
    """requests (a redirect's hop too) and Playwright's request contexts are refused before
    they send a write of dev's buffer, however its address was put together. Each address
    names a made-up host, so a refusal that failed could reach nothing."""
    with pytest.raises(conftest.DevBufferWrite, match="empties the scan buffer"):
        requests.post(urljoin("http://fcc.invalid:8000/api/state/", "../buffer/clear"), timeout=5)
    with pytest.raises(conftest.DevBufferWrite, match="replaces the scan buffer"):
        requests.post("http://fcc.invalid:8000/api/state/%s" % "buffer", json={"buffer": []}, timeout=5)
    with pytest.raises(conftest.DevBufferWrite, match="empties the scan buffer"):
        requests.Session().request("post", "http://fcc.invalid:8000/api//buffer/clear", timeout=5)
    api = isolated_page.context.request
    with pytest.raises(conftest.DevBufferWrite, match="empties the scan buffer"):
        api.post("http://fcc.invalid:8000/api/buffer/clear")
    with pytest.raises(conftest.DevBufferWrite, match="replaces the scan buffer"):
        api.fetch("/api/state/buffer", method="post", data={"buffer": []})


_BIRTH_DOC = "<!doctype html><title>fcc</title>"
# The page's own read of its buffer, after an optional save, as the dashboard does both.
_BUFFER_JS = """async (save) => {
    const at = '/api/state/buffer';
    try {
        if (save) await fetch(at, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                   body: JSON.stringify({buffer: save})});
        return await (await fetch(at)).json();
    } catch (e) {
        return 'unanswered: ' + e;
    }
}"""


def _opened(page, at="http://fcc.test/"):
    """`page` at a made-up address (`at`) its context answers, so a relative fetch has a host."""
    page.context.route(at, lambda route: route.fulfill(status=200, content_type="text/html", body=_BIRTH_DOC))
    page.goto(at)
    return page


def _passes_the_buffer_on(route):
    route.continue_()


def _fetches_the_buffer(route):
    route.fulfill(response=route.fetch())


def test_a_handler_that_passes_the_buffers_request_on_never_reaches_dev(_isolated_chromium):
    """The check of the end check's fixes (N9): the route check follows what a handler hands
    its route to, and a hand-on it can't follow (out of *args or **kw by a subscript, a
    factory's decorated inner handler) passed while the handler sent the page's buffer request
    to dev. Each pass is judged as it goes: a continue_() or fetch() of the page's buffer
    request is answered by the page's own buffer instead, the fetch() handing its handler an
    empty answer that sent nothing (never an exception there: one closes Playwright's whole
    connection), and the test fails at its end naming each. (This browser has no network, and
    the page's host, at the FCC's port, is made up.)"""
    context = _isolated_chromium.new_context()
    try:
        page = _opened(context.new_page(), "http://fcc.test:8000/")
        page.route("**/api/state/buffer", _passes_the_buffer_on)
        assert page.evaluate(_BUFFER_JS, [{"id": 5}]) == [{"id": 5}], "the page's own buffer answered"
        passed = list(conftest._REFUSED_PASSES)
        assert len(passed) == 2 and all("route.continue_()" in p for p in passed), passed
        assert "POST http://fcc.test:8000/api/state/buffer" in passed[0] and "replaces" in passed[0], passed
        assert "GET http://fcc.test:8000/api/state/buffer" in passed[1] and "reads" in passed[1], passed
    finally:
        context.close()
    fetching = _isolated_chromium.new_context()
    try:
        page = _opened(fetching.new_page(), "http://fcc.test:8000/")
        conftest.own_the_buffer(page.context, [{"id": 9}])
        page.route("**/api/state/buffer", _fetches_the_buffer)
        page.route("**/api/state/buffer", _fetches_the_buffer)   # a second refused handler, then the page's own
        assert page.evaluate(_BUFFER_JS, None) == [{"id": 9}], "the page's own buffer answered"
        fetched = conftest._REFUSED_PASSES[2:]
        assert len(fetched) == 2 and all("route.fetch()" in p and "reads" in p for p in fetched), fetched
        page.wait_for_timeout(50)   # the session's browser lives on (an exception in the handler closed it)
        with pytest.raises(conftest.DevBufferWrite) as said:
            conftest.say_refused_passes()   # what fails such a test at its end
        words = str(said.value)
        assert words.count("route.continue_()") == 2 and words.count("route.fetch()") == 1, words
        assert "nothing reached dev" in words and not conftest._REFUSED_PASSES, words
    finally:
        del conftest._REFUSED_PASSES[:]   # proved above: not this test's failure
        fetching.close()


def test_every_context_owns_a_buffer_from_its_birth(_isolated_chromium):
    """The check of the end check's fixes (N6, N7, N12, N13): the context rule above
    reads where a test owns what it makes, so a page it couldn't name or an ownership that
    ran later than it was written passed while its dashboard read dev's buffer. conftest
    now owns every context at its birth: a page of a context the test made, a sibling of
    it no name of the test holds (`page.context.new_page()`), and a page the browser made
    in a context of its own each read and save a buffer of their own, never the network
    (this browser has none: an unowned read fails)."""
    context = _isolated_chromium.new_context()
    try:
        first = _opened(context.new_page())
        assert first.evaluate(_BUFFER_JS, None) == []
        assert first.evaluate(_BUFFER_JS, [{"id": 57}]) == [{"id": 57}]
        sibling = _opened(first.context.new_page())
        assert sibling.evaluate(_BUFFER_JS, None) == [{"id": 57}], "its context's buffer"
    finally:
        context.close()
    page = _isolated_chromium.new_page()
    try:
        assert _opened(page).evaluate(_BUFFER_JS, None) == []
    finally:
        page.context.close()


def test_a_context_is_owned_at_its_birth_unless_its_test_means_devs_buffer(monkeypatch, request):
    """Each of Playwright's three ways to make a context is wrapped, the running test is
    the one whose marks judge it, and a test marked `shared_buffer` (which means dev's
    buffer) gets no buffer at birth; a persistent context and a page the browser makes are
    owned as a context is (a stand-in for each: the real persistent one is another
    browser)."""
    from playwright.sync_api import Browser, BrowserType

    for cls, name, _page in ((Browser, "new_context", False), (Browser, "new_page", True),
                             (BrowserType, "launch_persistent_context", False)):
        assert getattr(getattr(cls, name), "fcc_owns_its_buffer", False), f"{cls.__name__}.{name}"
    assert conftest._BUFFER_TEST[0] is request.node

    class Marked:
        def get_closest_marker(self, name):
            return object() if name == "shared_buffer" else None

    class Plain:
        def get_closest_marker(self, name):
            return None

    assert conftest.owns_its_buffer(None) and conftest.owns_its_buffer(Plain())
    assert not conftest.owns_its_buffer(Marked())

    routed = []

    class Context:
        def route(self, pattern, handler):
            routed.append(pattern)

    class Page:
        context = Context()

    persistent = conftest._own_at_birth(lambda self, *a, **k: Context(), False)
    in_its_own = conftest._own_at_birth(lambda self, *a, **k: Page(), True)
    monkeypatch.setattr(conftest, "_BUFFER_TEST", [Plain()])
    persistent(None, "profile")
    in_its_own(None)
    queue = ["**/api/state/queue", "**/api/state/queue/*"]
    assert [p for p in routed if "buffer" in p] == ["**/api/state/buffer"] * 2
    # And a print queue of its own (Group 70's review: FCC keeps the queue), every context.
    assert [p for p in routed if "queue" in p] == queue * 2
    assert len(routed) == 2 + 4
    monkeypatch.setattr(conftest, "_BUFFER_TEST", [Marked()])
    persistent(None, "profile")
    in_its_own(None)
    assert [p for p in routed if "buffer" in p] == ["**/api/state/buffer"] * 2, \
        "a test marked shared_buffer means dev's buffer"
    assert [p for p in routed if "queue" in p] == queue * 4, "and never dev's print queue"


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
