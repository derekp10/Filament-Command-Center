"""Group 67.4 (C10): every Activity Log line escapes the outside text it carries, in
every backend module.

state.add_log_entry's message is drawn into the dashboard's Activity Log as HTML
(CLAUDE.md, "Activity Log messages are HTML"), so a filament named "Silk <Gold>" drew
as "Silk " and an element, and an & or a < in a Spoolman refusal broke the line. Group
56.4 wrote this rule for the print deduct and monitor modules
(tests/test_deduct_accuracy_56.py); it lives here now, that file imports it, and it
reads every inventory-hub/*.py, non-recursively as tests/test_no_direct_extra_patch.py
does, so a new module is covered the day it lands.

The rule is an AST read, never a run. Every piece of outside text in an add_log_entry
message must go through an escape. The message may be an f-string, a +, % or .format()
build, written in the call or held in a variable the same function assigns (=, +=,
annotated) and then logs. Outside text is:
  - a name the rule knows as outside text: e, err, exc, why, cur, last (Group 56), and
    since 67.4 name, display, target, choice and label; any name holding "filename";
  - Spoolman's last error, spoolman_api.LAST_SPOOLMAN_ERROR;
  - a record's name, material or comment: `x.get('name')`, `x['material']`, and any
    attribute, subscript or call whose text holds "filename".
An escape is state.esc (67.4's one escaper), html.escape, or a module's own helper that
calls one of them (ESCAPE_HELPERS; test_every_escape_helper_escapes holds each to it).

A line that must carry such text raw goes in ALLOWED, with why. A floor of escapes and
offenders seen keeps a rule that stops seeing them from passing on nothing.

The test of a conditional (`a if why else b`) is never printed, so it isn't read.

What it can't see: outside text under another name (`n`, `t`, `fil_name`), a dict key
other than those three, an attribute of an exception (`e.err`), text built in another
function and passed in (a helper's return value), a message assembled from a list
("; ".join(parts)) whose parts are outside text, a variable placed INSIDE a message
(`f"❌ {msg}"`, where msg holds an exception's text: only a message that is a variable
as a whole is followed; following every one flagged 63 more on 2026-12-07, a mix of
real lines and false alarms, a follow-up, three of them fixed by hand), a place id, and
a log call that isn't `<something>.add_log_entry(...)`.
"""
from __future__ import annotations

import ast
import os
import re

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# Every call that escapes its argument. The bare names are each module's own helper;
# test_every_escape_helper_escapes checks every function so named escapes.
ESCAPE_HELPERS = {"_esc", "_audit_esc", "_esc_log", "_state_said"}
ESCAPES = {"state.esc", "html.escape", "print_deduct._esc", "logic._audit_esc"} | ESCAPE_HELPERS
FREE_TEXT_NAMES = {"e", "err", "exc", "why", "cur", "last",
                   "name", "display", "target", "choice", "label"}
RECORD_KEYS = {"name", "material", "comment"}

# Lines that carry outside text raw on purpose: (module, function, the text) -> why.
ALLOWED = {}


def _is_escape(node):
    return isinstance(node, ast.Call) and ast.unparse(node.func) in ESCAPES


def _record_key(node):
    """`x.get('name')` / `x.get('name', '')` or `x['name']`, for the three keys."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
            and node.args and isinstance(node.args[0], ast.Constant)):
        return node.args[0].value in RECORD_KEYS
    if isinstance(node, ast.Subscript):
        key = node.slice
        return isinstance(key, ast.Constant) and key.value in RECORD_KEYS
    return False


def _free_text(node):
    """Whether `node` is outside text (see the module's docstring)."""
    if isinstance(node, ast.Name):
        return node.id in FREE_TEXT_NAMES or "filename" in node.id
    if isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):
        if _record_key(node):
            return True
        text = ast.unparse(node)
        return "filename" in text or "LAST_SPOOLMAN_ERROR" in text
    return False


_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def unescaped_free_text(source, name):
    """(offenders, checked): offenders as "<module>:<line>: <text> (in <function>)",
    the innermost function that logs it, and `checked`, every escape and offender
    seen, for the floor. A message held in a variable is looked up in the function
    that logs it, then in each function around it (a closure's message)."""
    tree = ast.parse(source)
    offenders, checked = set(), set()
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    def enclosing(node):
        p = parents.get(node)
        while p is not None and not isinstance(p, _FUNCS):
            p = parents.get(p)
        return p

    assigns = {}          # function -> {variable: [values]}, its own nodes only
    logs = []             # (function, the add_log_entry call)
    for node in ast.walk(tree):
        fn = enclosing(node)
        if fn is None:
            continue
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            targets, value = [], None
        for target in targets:
            if isinstance(target, ast.Name):
                assigns.setdefault(fn, {}).setdefault(target.id, []).append(value)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_log_entry" and node.args):
            logs.append((fn, node))

    def visit(node, fn_name):
        if _is_escape(node):
            checked.add((name, node.lineno, ast.unparse(node)))
            return
        if isinstance(node, ast.FormattedValue):
            visit(node.value, fn_name)
            return
        if isinstance(node, ast.IfExp):
            # `a if why else b`: the test is never printed, only the two answers.
            visit(node.body, fn_name)
            visit(node.orelse, fn_name)
            return
        if _free_text(node):
            text = ast.unparse(node)
            checked.add((name, node.lineno, text))
            if (name, fn_name, text) not in ALLOWED:
                offenders.add(f"{name}:{node.lineno}: {text} (in {fn_name})")
            return
        for child in ast.iter_child_nodes(node):
            visit(child, fn_name)

    for fn, call in logs:
        msg = call.args[0]
        if not isinstance(msg, ast.Name):
            visit(msg, fn.name)
            continue
        scope = fn
        while scope is not None and msg.id not in assigns.get(scope, {}):
            scope = enclosing(scope)
        for expr in (assigns[scope][msg.id] if scope is not None else []):
            visit(expr, fn.name)
    return sorted(offenders), checked


def _modules():
    return sorted(f for f in os.listdir(HUB) if f.endswith(".py"))


def _scan_all():
    offenders, checked = [], set()
    for mod in _modules():
        with open(os.path.join(HUB, mod), encoding="utf-8") as fh:
            bad, seen = unescaped_free_text(fh.read(), mod)
        offenders += bad
        checked |= seen
    return offenders, checked


def test_the_rule_catches_raw_outside_text():
    """Its own unit test: Group 56's cases, and 67.4's names and record keys."""
    src = ("def f(filename, rec, e, err, why, exc, display_filename, name, display, target, choice, label, fil):\n"
           "    state.add_log_entry(f\"ok '{state.esc(filename)}' {html.escape(e, quote=False)}\", 'INFO')\n"
           "    state.add_log_entry(f\"ok {print_deduct._esc(err)} {_esc(why)} {_audit_esc(name)}\", 'INFO')\n"
           "    msg = f\"bad '{rec.get('filename')}'\"\n"
           "    state.add_log_entry(msg, 'INFO')\n"
           "    state.add_log_entry(f\"bad '{filename}' {e}\", 'INFO')\n"
           "    m2 = 'x'\n"
           "    m2 += f\"bad {err}\"\n"
           "    state.add_log_entry(m2, 'INFO')\n"
           "    state.add_log_entry('bad %s' % display_filename, 'INFO')\n"
           "    state.add_log_entry('bad {}'.format(why), 'INFO')\n"
           "    state.add_log_entry(f\"bad {spoolman_api.LAST_SPOOLMAN_ERROR} {exc}\", 'INFO')\n"
           "    state.add_log_entry(f\"bad {name} {display} {target} {choice} {label}\", 'INFO')\n"
           "    state.add_log_entry(f\"bad {fil.get('name')} {fil['material']} {fil.get('comment', '')}\", 'INFO')\n"
           "    state.add_log_entry(f\"fine {fil.get('id')} {fil['vendor']} {len(rec)} {printer}\", 'INFO')\n"
           "    state.add_log_entry(f\"ok {state.esc(why)}\" if why else 'none', 'INFO')\n")
    offenders, checked = unescaped_free_text(src, "x.py")
    # rec.get('filename'), filename, e, err, % display_filename, .format(why),
    # LAST_SPOOLMAN_ERROR, exc, name, display, target, choice, label, and the three keys
    # (the conditional's `if why` is never printed, so it is none of them)
    assert len(offenders) == 16, offenders
    assert len(checked) == 22, checked      # the 16 and 6 escapes


def test_every_escape_helper_escapes():
    """A call of a helper named in ESCAPE_HELPERS counts as an escape: every function
    of that name, in any module, must return state.esc(...) or html.escape(...), or
    be print_monitor._state_said, which escapes the state it doesn't know."""
    found = []
    for mod in _modules():
        with open(os.path.join(HUB, mod), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for fn in ast.walk(tree):
            if not (isinstance(fn, ast.FunctionDef) and fn.name in ESCAPE_HELPERS):
                continue
            found.append(f"{mod}:{fn.name}")
            text = ast.unparse(fn)
            assert re.search(r"\b(state\.esc|html\.escape|_esc)\(", text), f"{mod}:{fn.name} doesn't escape"
    assert found, "the helpers moved: update ESCAPE_HELPERS"


def test_every_activity_log_line_escapes_its_outside_text():
    offenders, checked = _scan_all()
    assert not offenders, (
        "Activity Log lines are HTML: put outside text through state.esc(...):\n" + "\n".join(offenders))
    # A floor: a rule that stops seeing the escapes fails instead of passing on nothing.
    assert len(checked) >= FLOOR, len(checked)


def test_every_allowed_line_is_still_there():
    """A stale allowance is red: the line it allowed is gone or now escaped."""
    global ALLOWED
    kept, ALLOWED = ALLOWED, {}
    try:
        offenders, _checked = _scan_all()
    finally:
        ALLOWED = kept
    seen = {(o.split(":", 1)[0], o.rsplit("(in ", 1)[1].rstrip(")"), o.split(": ", 1)[1].rsplit(" (in ", 1)[0])
            for o in offenders}
    stale = [key for key in ALLOWED if key not in seen]
    assert not stale, f"take these out of ALLOWED: {stale}"


# Escapes and offenders seen: 359 on 2026-12-07. Set well under that, so a log line taken
# out never turns it red, while a rule that stops seeing the escapes (state.esc renamed,
# the helpers moved) does.
FLOOR = 300
