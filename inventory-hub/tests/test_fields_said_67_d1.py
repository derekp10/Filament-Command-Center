"""Group 67's D1, revised at Derek's word (2026-12-07): one of FCC's fields that isn't set
up in Spoolman is a bigger issue, said in the Activity Log and in the server log.

Derek, after its first build (one WARNING line at FCC's start): "if we're getting a
notification in the logs, and data isn't being saved, that sounds like the script to set
up/update spoolman with new fields for tracking stuff failed, and probably should be a
bigger issue and be brought to the attention both in the activity log, and in the server
logs, so the user can see what happened, and in my case at least, tell you to fix it."
Then "build all three" of what was offered:

1. At FCC's start, a field that isn't set up is a red (ERROR) Activity Log line, with an
   ERROR server-log line for each field holding Spoolman's full answer. FCC now also sets
   up every SYSTEM_MANAGED_EXTRAS key itself (every Undo and load writes them all, and
   Pre-Archive Location (system) was set up only by the update's setup script), and
   checks the fields only that script adds (tests/test_startup_fields_67_3.py has the
   start's lines).
2. A save Spoolman refuses for a field it doesn't know names the field: in
   refusal_words' words for the page, and in ONE red Activity Log line from the write
   helper itself, at most once every 10 minutes per field (the Activity Log keeps its
   last 50 lines, so the start's line can be gone when a save fails).
3. A field FCC couldn't check at its start (Spoolman wasn't answering yet: TrueNAS can
   start FCC first) is no alarm: FCC checks it again on its own once Spoolman answers
   (start_field_recheck, from app.py's __main__ in the serving process only), then says
   how it went; a save refused for a field Spoolman doesn't know wakes that re-check.

Spoolman 0.27.1's refusal, read on dev on 2026-12-07 (a PATCH of the test suite's own
vendor #41 with a made-up extra; nothing written): HTTP 400
{"message":"Unknown extra field __fcc_probe_unknown__."}. The repo's Spoolman fake words
the same refusal "Invalid extra field: Unknown extra field <key>.": both are read.
"""
from __future__ import annotations

import ast
import copy
import os
import re
import sys
import threading
import types
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import spoolman_api  # noqa: E402
import state  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake, _Resp  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SM = "http://spoolman.test:7913"
UNREACHED = requests.exceptions.ConnectionError(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Max retries exceeded with url: /api/v1/field/x "
    "(Caused by NewConnectionError('Failed to establish a new connection: [WinError 10061]'))")
SLOW = requests.exceptions.ReadTimeout(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Read timed out. (read timeout=5)")

AGAIN = "When FCC checked again once Spoolman answered, "
RED_TAIL = "Restarting FCC tries again; the server log (hub.log) has the details."
SAVE_LINE = ("🛑 Spoolman refused a save: FCC's field “Pre-Box Location (system)” isn't set up in Spoolman, "
             "so every save that uses it fails. Restart FCC: when it starts it sets up what it can, and says "
             "here what's still missing. The server log (hub.log) has Spoolman's answer.")
SAVE_WORDS = ("Spoolman refused it: FCC's field “Pre-Box Location (system)” isn't set up in Spoolman. "
              "Restart FCC: when it starts it sets up what it can, and the Activity Log says what's still "
              "missing.")
REAL_REFUSAL = (400, {"message": "Unknown extra field fcc_pre_box_location."})


def _labels():
    return getattr(spoolman_api, "_FCC_EXTRA_FIELD_LABELS", {})


def _required():
    return ([("filament",) + t for t in spoolman_api.REQUIRED_FILAMENT_EXTRAS]
            + [("spool",) + t for t in spoolman_api.REQUIRED_SPOOL_EXTRAS]
            + [("vendor",) + t for t in spoolman_api.REQUIRED_VENDOR_EXTRAS])


def _everything():
    """Spoolman's field lists with every FCC field set up, as the update's setup script
    and FCC's start leave them."""
    names = {(e, k): n for e, k, n, _t in _required()}
    out = {}
    for entity, keys in spoolman_api._FCC_EXTRA_FIELD_TYPES.items():
        for key, ftype in keys.items():
            name = names.get((entity, key)) or _labels().get(entity, {}).get(key, key)
            out.setdefault(entity, []).append({"key": key, "name": name, "field_type": ftype})
    return out


class FieldFake(SpoolmanHTTPFake):
    """The fake, with Spoolman's field registration (a POST adds the field or updates
    it) and a switch for a Spoolman that isn't answering at all."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.posts = []
        self.unreachable = False

    def get(self, url, timeout=None, **kw):
        if self.unreachable:
            self.gets.append(urlsplit(str(url)).path.rstrip("/"))
            raise UNREACHED
        return super().get(url, timeout=timeout, **kw)

    def post(self, url, json=None, timeout=None, **kw):  # noqa: A002 (requests' own name)
        path = urlsplit(str(url)).path.rstrip("/")
        if self.unreachable:
            raise UNREACHED
        self.posts.append(path)
        answer = self._scripted("POST", path)
        if answer is not None:
            return answer
        entity, key = re.fullmatch(r"/api/v1/field/(spool|filament|vendor)/(\w+)", path).groups()
        fields = self.fields.setdefault(entity, [])
        for f in fields:
            if f["key"] == key:
                f.update(json or {})
                return _Resp(200, copy.deepcopy(fields))
        fields.append({"key": key, **(json or {})})
        return _Resp(200, copy.deepcopy(fields))

    def drop(self, entity, key):
        self.fields[entity] = [f for f in self.fields.get(entity, []) if f["key"] != key]

    def has(self, entity, key):
        return any(f["key"] == key for f in self.fields.get(entity, []))


@pytest.fixture
def sm(monkeypatch):
    fake = FieldFake(fields=_everything())
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    monkeypatch.setattr(spoolman_api.requests, "post", fake.post)
    monkeypatch.setattr(spoolman_api.requests, "patch", fake.patch)
    lines, errors = [], []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: lines.append((category, msg)))
    monkeypatch.setattr(state.logger, "error", lambda msg, *a, **k: errors.append(str(msg)))
    if hasattr(spoolman_api, "_FIELD_RECHECK"):
        monkeypatch.setattr(spoolman_api, "_FIELD_RECHECK", {"started": False, "unchecked": []})
    fake.lines, fake.errors = lines, errors
    return fake


# --- the field lists ----------------------------------------------------------------------

def test_fcc_sets_up_every_field_its_moves_and_undo_write():
    """Every Undo and every load writes every SYSTEM_MANAGED_EXTRAS key, and Spoolman
    refuses a whole save that carries a field it doesn't know, so FCC's start sets each
    one up itself, not only the update's setup script. RED on 71cc0c80: Pre-Archive
    Location (system) (Group 63.3), Container / MMU Slot, Physical Source and Physical
    Source Slot were the setup script's alone."""
    own = {key for key, _name, _type in spoolman_api.REQUIRED_SPOOL_EXTRAS}
    assert set(spoolman_api.SYSTEM_MANAGED_EXTRAS) <= own, sorted(set(spoolman_api.SYSTEM_MANAGED_EXTRAS) - own)


def _setup_fields_names():
    """{entity: {key: label}} from setup_fields.py's create_field calls and its
    filament_standards list."""
    tree = ast.parse((REPO / "setup-and-rebuild" / "setup_fields.py").read_text(encoding="utf-8"))
    out = {"spool": {}, "filament": {}, "vendor": {}}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "filament_standards" for t in node.targets):
            for elt in node.value.elts:
                key, name, _ftype = (c.value for c in elt.elts)
                out["filament"][key] = name
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "create_field":
            args = [a.value if isinstance(a, ast.Constant) else None for a in node.args]
            if len(args) >= 3 and all(isinstance(a, str) for a in args[:3]):
                out[args[0]][args[1]] = args[2]
    return out


def test_every_fcc_field_has_the_label_setup_fields_and_the_start_give_it():
    """A refused save names the field by its label. RED on 71cc0c80: no labels."""
    labels = getattr(spoolman_api, "_FCC_EXTRA_FIELD_LABELS", None)
    assert labels is not None, "spoolman_api._FCC_EXTRA_FIELD_LABELS is missing"
    script = _setup_fields_names()
    for entity, key, name, _t in _required():
        assert script.get(entity, {}).get(key, name) == name, (entity, key, "the start and the setup script disagree")
        script.setdefault(entity, {})[key] = name
    assert {e: {k: v for k, v in keys.items() if k in spoolman_api._FCC_EXTRA_FIELD_TYPES.get(e, {})}
            for e, keys in script.items()} == labels
    assert {e: set(k) for e, k in labels.items()} == {e: set(k) for e, k in spoolman_api._FCC_EXTRA_FIELD_TYPES.items()}


# --- a refused save names the field (2) ---------------------------------------------------

@pytest.mark.parametrize("said", [
    "Unknown extra field fcc_pre_box_location.",                           # Spoolman 0.27.1
    "Invalid extra field: Unknown extra field fcc_pre_box_location.",      # the repo's fake
])
def test_refusal_words_name_a_field_spoolman_doesnt_know(said):
    """RED on 71cc0c80: "Spoolman refused it: Unknown extra field fcc_pre_box_location." """
    import json
    assert spoolman_api.refusal_words(f"HTTP 400: {json.dumps({'message': said})}") == SAVE_WORDS


def test_refusal_words_for_a_field_that_isnt_fccs():
    assert spoolman_api.refusal_words('HTTP 400: {"message":"Unknown extra field old_notes."}') == (
        "Spoolman refused it: it has no field named “old_notes”.")


def test_refusal_words_for_any_other_refusal_are_as_before():
    assert spoolman_api.refusal_words('HTTP 400: {"message": "Value is not a string."}') == (
        "Spoolman refused it: Value is not a string.")


def _records(fake):
    fake.add("spool", 57, filament={"id": 12, "name": "Galaxy Black"}, location="SHELF-2",
             initial_weight=1000, used_weight=100)
    fake.add("filament", 12, name="Galaxy Black", vendor=None)
    fake.add("vendor", 4, name="Sunlu")


WRITES = {
    "update_spool": ("PATCH", "/api/v1/spool/57",
                     lambda: spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})),
    "update_filament": ("PATCH", "/api/v1/filament/12",
                        lambda: spoolman_api.update_filament(12, {"extra": {"nozzle_temp_max": '"230"'}})),
    "update_vendor": ("PATCH", "/api/v1/vendor/4",
                      lambda: spoolman_api.update_vendor(4, {"extra": {"website": '"https://example.com"'}})),
    "create_spool": ("POST", "/api/v1/spool",
                     lambda: spoolman_api.create_spool({"filament_id": 12, "extra": {"fcc_pre_box_location": '""'}})),
    "create_filament": ("POST", "/api/v1/filament",
                        lambda: spoolman_api.create_filament({"name": "Jet", "material": "PLA",
                                                              "extra": {"nozzle_temp_max": '"230"'}})),
    "create_vendor": ("POST", "/api/v1/vendor",
                      lambda: spoolman_api.create_vendor({"name": "Sunlu 2", "extra": {"website": '""'}})),
}


@pytest.mark.parametrize("write", sorted(WRITES))
def test_a_save_refused_for_a_field_spoolman_doesnt_know_is_one_red_line(sm, write):
    """Whatever the door, the write helper says it once, in the Activity Log and (ERROR
    level, add_log_entry's copy) in the server log. RED on 71cc0c80: no line."""
    _records(sm)
    verb, path, call = WRITES[write]
    sm.script(verb, path, REAL_REFUSAL)
    assert not call(), "the refusal still answers as a failure"
    assert spoolman_api.LAST_SPOOLMAN_ERROR.startswith("HTTP 400:"), spoolman_api.LAST_SPOOLMAN_ERROR
    assert sm.lines == [("ERROR", SAVE_LINE)], sm.lines


def test_the_red_line_is_said_once_every_10_minutes_per_field(sm):
    """A move of 20 spools is one line, not 20. RED on 71cc0c80: no line."""
    _records(sm)
    for _ in range(3):
        sm.script("PATCH", "/api/v1/spool/57", REAL_REFUSAL)
        spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
    assert sm.lines == [("ERROR", SAVE_LINE)], sm.lines
    sm.script("PATCH", "/api/v1/spool/57", (400, {"message": "Unknown extra field fcc_pre_audit_location."}))
    spoolman_api.update_spool(57, {"extra": {"fcc_pre_audit_location": '"SHELF-2:@2026-12-07"'}})
    assert len(sm.lines) == 2 and "“Pre-Audit Location (system)”" in sm.lines[1][1], "another field: its own line"
    spoolman_api._UNKNOWN_FIELD_SAID["fcc_pre_box_location"] -= 601
    sm.script("PATCH", "/api/v1/spool/57", REAL_REFUSAL)
    spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
    assert sm.lines[2:] == [("ERROR", SAVE_LINE)], "said again once 10 minutes have passed"


def test_a_key_spoolman_names_is_escaped_in_the_line(sm):
    _records(sm)
    sm.script("PATCH", "/api/v1/spool/57", (400, {"message": "Unknown extra field <b>notes</b>."}))
    spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
    assert sm.lines == [("ERROR", "🛑 Spoolman refused a save: it has no field named “&lt;b&gt;notes&lt;/b&gt;”, so "
                                  "every save that uses that field fails. The server log (hub.log) has Spoolman's "
                                  "answer.")]


def test_any_other_refusal_says_nothing_more(sm):
    _records(sm)
    sm.script("PATCH", "/api/v1/spool/57", (400, {"message": "Value is not a string."}))
    spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
    assert sm.lines == []


def test_a_refused_save_wakes_the_recheck(sm):
    """RED on 71cc0c80: no re-check to wake."""
    wake = getattr(spoolman_api, "_FIELD_RECHECK_WAKE", None)
    assert wake is not None, "spoolman_api._FIELD_RECHECK_WAKE is missing"
    wake.clear()
    _records(sm)
    sm.script("PATCH", "/api/v1/spool/57", REAL_REFUSAL)
    spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
    assert wake.is_set()


# --- the re-check once Spoolman answers (3) ---------------------------------------------

def _start_down(sm):
    """FCC's start with Spoolman not answering: every field waits for the re-check."""
    sm.unreachable = True
    spoolman_api.ensure_required_extras()
    sm.unreachable = False
    pending = spoolman_api.fields_unchecked()
    sm.lines.clear()
    sm.errors.clear()
    return pending


def test_a_start_with_spoolman_down_leaves_every_field_for_the_recheck(sm):
    """RED on 71cc0c80: nothing kept to check again, and each field tried (up to 5 s
    apiece, holding FCC's start)."""
    sm.unreachable = True
    spoolman_api.ensure_required_extras()
    assert sm.gets == ["/api/v1/field/spool"] and sm.posts == [], "one read, nothing more tried"
    pending = spoolman_api.fields_unchecked()
    assert len(pending) == len(spoolman_api._FIELD_RECHECK["unchecked"]) == sum(
        len(k) for k in spoolman_api._FCC_EXTRA_FIELD_TYPES.values())
    assert [c for c, _m in sm.lines] == ["INFO"], sm.lines
    assert sm.errors == [], "a field FCC couldn't check is no error"


def test_the_recheck_waits_while_spoolman_is_down_then_sets_up_what_is_missing(sm):
    pending = _start_down(sm)
    sm.drop("vendor", "website")
    sm.unreachable = True
    waits = []

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            sm.unreachable = False
        return False

    spoolman_api.recheck_fields(pending, waits=(15, 30), wait=wait)
    assert waits == [15, 30]
    assert sm.posts == ["/api/v1/field/vendor/website"], "nothing tried while Spoolman was down"
    assert sm.has("vendor", "website")
    assert sm.lines == [("INFO", f"ℹ️ {AGAIN}it set up 1 of its fields that Spoolman didn't have: Vendor Website.")]


def test_the_recheck_says_so_when_every_field_was_there(sm):
    pending = _start_down(sm)
    spoolman_api.recheck_fields(pending, waits=(0,), wait=lambda s: False)
    assert sm.posts == []
    assert sm.lines == [("INFO", f"✅ {AGAIN}every one of its fields was set up in Spoolman.")]


def test_the_recheck_goes_red_when_a_field_still_cant_be_set_up(sm):
    pending = _start_down(sm)
    sm.drop("vendor", "website")
    sm.script("POST", "/api/v1/field/vendor/website", (422, {"detail": "name too long"}))
    spoolman_api.recheck_fields(pending, waits=(0,), wait=lambda s: False)
    assert sm.lines == [("ERROR", f"🛑 {AGAIN}1 of its fields wasn't set up in Spoolman, so every save that uses "
                                  f"it fails: Vendor Website (Spoolman refused it: name too long). {RED_TAIL}")]
    assert any("vendor/website" in e and "name too long" in e for e in sm.errors), sm.errors


def test_the_recheck_goes_red_for_a_setup_script_field_that_isnt_there(sm):
    pending = _start_down(sm)
    sm.drop("filament", "slicer_profile")
    spoolman_api.recheck_fields(pending, waits=(0,), wait=lambda s: False)
    assert sm.lines == [("ERROR", f"🛑 {AGAIN}1 of its fields wasn't set up in Spoolman, so every save that uses "
                                  f"it fails: Slicer Profile (FCC can't add it: the update's setup script does). "
                                  f"The server log (hub.log) has the details.")]
    assert "/api/v1/field/filament/slicer_profile" not in sm.posts, "FCC never sets up a setup-script field"


def test_a_lost_answer_on_the_recheck_is_tried_again(sm):
    pending = _start_down(sm)
    sm.drop("vendor", "website")
    sm.script("POST", "/api/v1/field/vendor/website", SLOW)
    waits = []
    spoolman_api.recheck_fields(pending, waits=(0, 5), wait=lambda s: waits.append(s))
    assert waits == [0, 5], "a second pass for the field whose answer was lost"
    assert sm.has("vendor", "website")
    assert sm.lines == [("INFO", f"ℹ️ {AGAIN}it set up 1 of its fields that Spoolman didn't have: Vendor Website.")]


def test_start_field_recheck_starts_one_thread_and_only_with_something_to_check(monkeypatch):
    started, ran = [], []

    class Thread:                       # runs its target at start(), and says how it was made
        def __init__(self, target=None, args=(), name=None, daemon=None):
            self.target, self.args, self.name, self.daemon = target, args, name, daemon

        def start(self):
            started.append((self.name, self.daemon))
            self.target(*self.args)

    monkeypatch.setattr(spoolman_api, "threading", types.SimpleNamespace(Thread=Thread))
    monkeypatch.setattr(spoolman_api, "_FIELD_RECHECK", {"started": False, "unchecked": []})
    monkeypatch.setattr(spoolman_api, "recheck_fields", lambda items, **kw: ran.append(list(items)))
    spoolman_api.start_field_recheck()
    assert started == [] and spoolman_api._FIELD_RECHECK["started"] is False, "nothing to check: no thread"
    item = ("add", "vendor", "website", "Vendor Website", "text")
    spoolman_api._FIELD_RECHECK["unchecked"] = [item]
    spoolman_api.start_field_recheck()
    assert started == [("fcc-field-recheck", True)] and ran == [[item]]
    assert spoolman_api._FIELD_RECHECK["started"] is True
    spoolman_api.start_field_recheck()
    assert len(started) == 1, "once per process"


def test_the_recheck_starts_only_from_apps_main_in_the_serving_process():
    """Nothing starts a thread at import (CLAUDE.md, the backend module map's rules)."""
    import app  # noqa: F401  (its import runs no __main__)
    assert spoolman_api._FIELD_RECHECK["started"] is False
    assert not any(t.name == "fcc-field-recheck" for t in threading.enumerate())
    src = (REPO / "inventory-hub" / "app.py").read_text(encoding="utf-8")
    assert src.count("spoolman_api.start_field_recheck(") == 1
    main = src.index("if __name__ == '__main__':")
    serving = src.index("if (not _dev) or os.environ.get('WERKZEUG_RUN_MAIN', '').lower() == 'true':")
    call = src.index("spoolman_api.start_field_recheck(")
    run = src.index("app.run(host=")
    assert main < serving < call < run, "started in the serving process, before the server runs"
    for py in (REPO / "inventory-hub").glob("*.py"):
        if py.name not in ("app.py", "spoolman_api.py"):
            assert "start_field_recheck" not in py.read_text(encoding="utf-8"), py.name
