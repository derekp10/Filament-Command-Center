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

The review of D1 (two reviewers, 2026-12-07): the re-check's closing ✅ could sit on top of
a red line that was still true (once every field it waited on is checked, it now looks
again at those found missing), a refused save said "Restart FCC" for a field only the
update's setup script adds (it now says to run the update), a field whose label another
kind of record's field shares is named with the records that carry it, the save's red
line is said from the refusal the helper worded (not the module global another thread
may have replaced), and app.py sets up FCC's fields in the serving process only, as it
starts the re-check there.

The check of those fixes (three verifiers, 2026-12-07) found no bug in the code, but fixes
the tests here couldn't see go: an add field the start found missing, a field a middle pass
finds missing, a lost answer in the last pass's look-again, the creates' kind of record, a
refusal inside the 10 minutes still waking the re-check, and the serving `if` running its
calls whatever else happens. The guards below hold them, each saying what it would catch.
And the start's and the re-check's red line now says to run FCC's update for a field only
its setup script adds, as the save's line does: RED on 9ad1caeb where a case says so.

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
# A field only the update's setup script adds: no restart sets it up (the review of D1).
SCRIPT_SAVE_LINE = ("🛑 Spoolman refused a save: FCC's field “Spool Type” isn't set up in Spoolman, so every "
                    "save that uses it fails. Run FCC's update again: its setup script sets it up, and FCC says "
                    "here what's still missing when it starts. The server log (hub.log) has Spoolman's answer.")
SCRIPT_SAVE_WORDS = ("Spoolman refused it: FCC's field “Spool Type” isn't set up in Spoolman. Run FCC's update "
                     "again: its setup script sets it up, and the Activity Log says what's still missing when FCC "
                     "starts.")
# The red line's end (the check of the review of D1): FCC's update for a field only its
# setup script adds, a restart for one FCC adds itself, and both when both are missing.
SCRIPT_TAIL = "Running FCC's update again sets it up; the server log (hub.log) has the details."
BOTH_TAIL = ("Running FCC's update again sets up the ones FCC can't add, and FCC tries the others again when "
             "it starts; the server log (hub.log) has the details.")
DONE = f"✅ {AGAIN}every one of its fields was set up in Spoolman."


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
        monkeypatch.setattr(spoolman_api, "_FIELD_RECHECK", {"started": False, "unchecked": [], "missing": []})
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


def test_refusal_words_for_a_field_only_the_setup_script_adds_say_to_run_the_update():
    """The review of D1 (both reviewers): a restart sets up only the fields FCC adds
    itself, so "Restart FCC" for a field only the update's setup script adds sent a person
    to restart FCC, maybe mid-print, for nothing. RED on 212cc0f6: "Restart FCC"."""
    assert spoolman_api.refusal_words('HTTP 400: {"message":"Unknown extra field spool_type."}') == SCRIPT_SAVE_WORDS


def test_no_key_is_fccs_to_add_on_one_entity_and_the_setup_scripts_alone_on_another():
    """refusal_words has no entity to go by (its words follow a save the person made), so
    each key is one kind wherever it is: FCC's start sets it up, or only the setup script
    does."""
    own = {(e, k) for e, k, _n, _t in _required()}
    for key in {k for keys in spoolman_api._FCC_EXTRA_FIELD_TYPES.values() for k in keys}:
        kinds = {(e, key) in own for e, keys in spoolman_api._FCC_EXTRA_FIELD_TYPES.items() if key in keys}
        assert len(kinds) == 1, key


@pytest.mark.parametrize("key, label", [
    ("fcc_pre_box_location", "Pre-Box Location (system)"),     # a spool field FCC sets up itself
    ("nozzle_temp_max", "Nozzle Temp Max"),                     # a filament one
    ("website", "Vendor Website"),                              # a manufacturer's
])
def test_refusal_words_say_restart_for_a_field_fcc_adds_on_any_kind_of_record(key, label):
    """A guard (the check of the review of D1): refusal_words has no kind of record to go
    by, so a field FCC sets up itself is one on whichever kind has it. Looked up on spools
    alone, a filament's or a manufacturer's own field read as one only the update adds."""
    assert spoolman_api.refusal_words(f'HTTP 400: {{"message":"Unknown extra field {key}."}}') == (
        SAVE_WORDS.replace("Pre-Box Location (system)", label))


def _records(fake):
    fake.add("spool", 57, filament={"id": 12, "name": "Galaxy Black"}, location="SHELF-2",
             initial_weight=1000, used_weight=100)
    fake.add("filament", 12, name="Galaxy Black", vendor=None)
    fake.add("vendor", 4, name="Sunlu")


# Each helper, with the field its refusal names: one of the fields its kind of record has.
WRITES = {
    "update_spool": ("PATCH", "/api/v1/spool/57", "fcc_pre_box_location",
                     lambda: spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})),
    "update_filament": ("PATCH", "/api/v1/filament/12", "nozzle_temp_max",
                        lambda: spoolman_api.update_filament(12, {"extra": {"nozzle_temp_max": '"230"'}})),
    "update_vendor": ("PATCH", "/api/v1/vendor/4", "website",
                      lambda: spoolman_api.update_vendor(4, {"extra": {"website": '"https://example.com"'}})),
    "create_spool": ("POST", "/api/v1/spool", "fcc_pre_box_location",
                     lambda: spoolman_api.create_spool({"filament_id": 12, "extra": {"fcc_pre_box_location": '""'}})),
    "create_filament": ("POST", "/api/v1/filament", "nozzle_temp_max",
                        lambda: spoolman_api.create_filament({"name": "Jet", "material": "PLA",
                                                              "extra": {"nozzle_temp_max": '"230"'}})),
    "create_vendor": ("POST", "/api/v1/vendor", "website",
                      lambda: spoolman_api.create_vendor({"name": "Sunlu 2", "extra": {"website": '""'}})),
}
SAID_AS = {"fcc_pre_box_location": "Pre-Box Location (system)", "nozzle_temp_max": "Nozzle Temp Max",
           "website": "Vendor Website"}


@pytest.mark.parametrize("write", sorted(WRITES))
def test_a_save_refused_for_a_field_spoolman_doesnt_know_is_one_red_line(sm, write):
    """Whatever the door, the write helper says it once, in the Activity Log and (ERROR
    level, add_log_entry's copy) in the server log, naming the field by its label on the
    kind of record the helper writes. RED on 71cc0c80: no line."""
    _records(sm)
    verb, path, key, call = WRITES[write]
    sm.script(verb, path, (400, {"message": f"Unknown extra field {key}."}))
    assert not call(), "the refusal still answers as a failure"
    assert spoolman_api.LAST_SPOOLMAN_ERROR.startswith("HTTP 400:"), spoolman_api.LAST_SPOOLMAN_ERROR
    assert sm.lines == [("ERROR", SAVE_LINE.replace("Pre-Box Location (system)", SAID_AS[key]))], sm.lines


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
    said = spoolman_api._UNKNOWN_FIELD_SAID
    for k in [k for k in said if "fcc_pre_box_location" in (k if isinstance(k, tuple) else (k,))]:
        said[k] -= 601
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


def test_a_save_refused_for_a_field_only_the_setup_script_adds_says_to_run_the_update(sm):
    """RED on 212cc0f6: "Restart FCC", which sets up no such field."""
    _records(sm)
    sm.script("PATCH", "/api/v1/spool/57", (400, {"message": "Unknown extra field spool_type."}))
    spoolman_api.update_spool(57, {"extra": {"spool_type": '"Cardboard"'}})
    assert sm.lines == [("ERROR", SCRIPT_SAVE_LINE)], sm.lines


def test_a_save_refused_for_a_field_two_kinds_of_record_share_says_which_records_carry_it(sm):
    """Needs Label Print is a spool field and a filament field. RED on 212cc0f6: the line
    didn't say which, and the two shared one 10-minute limit (the filament's went
    unsaid)."""
    _records(sm)
    sm.script("PATCH", "/api/v1/spool/57", (400, {"message": "Unknown extra field needs_label_print."}))
    spoolman_api.update_spool(57, {"extra": {"needs_label_print": "true"}})
    sm.script("PATCH", "/api/v1/filament/12", (400, {"message": "Unknown extra field needs_label_print."}))
    spoolman_api.update_filament(12, {"extra": {"needs_label_print": "true"}})
    assert [m for _c, m in sm.lines] == [
        SCRIPT_SAVE_LINE.replace("“Spool Type”", "“Needs Label Print” on spools"),
        SCRIPT_SAVE_LINE.replace("“Spool Type”", "“Needs Label Print” on filaments")], sm.lines


NEEDS_LABEL = (400, {"message": "Unknown extra field needs_label_print."})
# The helpers that write a kind of record with a field another kind shares (Needs Label
# Print is a spool field and a filament field), each with the words for its kind.
SHARED = {
    "update_spool": ("PATCH", "/api/v1/spool/57", "spools",
                     lambda: spoolman_api.update_spool(57, {"extra": {"needs_label_print": "true"}})),
    "create_spool": ("POST", "/api/v1/spool", "spools",
                     lambda: spoolman_api.create_spool({"filament_id": 12, "extra": {"needs_label_print": "true"}})),
    "update_filament": ("PATCH", "/api/v1/filament/12", "filaments",
                        lambda: spoolman_api.update_filament(12, {"extra": {"needs_label_print": "true"}})),
    "create_filament": ("POST", "/api/v1/filament", "filaments",
                        lambda: spoolman_api.create_filament({"name": "Jet", "material": "PLA",
                                                              "extra": {"needs_label_print": "true"}})),
}


@pytest.mark.parametrize("write", sorted(SHARED))
def test_each_helper_names_the_kind_of_record_it_writes(sm, write):
    """A guard (the check of the review of D1): only the two updates' kind of record was
    pinned, so a create that lost its own named “Needs Label Print” with no "on spools"."""
    _records(sm)
    verb, path, kind, call = SHARED[write]
    sm.script(verb, path, NEEDS_LABEL)
    call()
    assert sm.lines == [("ERROR", SCRIPT_SAVE_LINE.replace("“Spool Type”", f"“Needs Label Print” on {kind}"))], sm.lines


def test_a_save_and_a_create_of_one_kind_of_record_share_its_10_minutes(sm):
    """One field on one kind of record is one line every 10 minutes, whichever helper met
    the refusal. A guard (the check of the review of D1): a create that lost its kind of
    record kept 10 minutes of its own, and said the line again."""
    _records(sm)
    for write in ("update_spool", "create_spool", "update_filament", "create_filament"):
        verb, path, _kind, call = SHARED[write]
        sm.script(verb, path, NEEDS_LABEL)
        call()
    assert [m for _c, m in sm.lines] == [
        SCRIPT_SAVE_LINE.replace("“Spool Type”", "“Needs Label Print” on spools"),
        SCRIPT_SAVE_LINE.replace("“Spool Type”", "“Needs Label Print” on filaments")], sm.lines


def test_a_spool_save_refused_for_a_field_only_filaments_have_names_no_field_of_fccs(sm):
    """Nozzle Temp Max is FCC's on filaments, not on spools, so a spool save refused for it
    names a field the spool record hasn't got. A guard (the check of the review of D1):
    with its label looked up on any kind of record, the line called it FCC's field and
    said to run the update, which sets up no such spool field."""
    _records(sm)
    sm.script("PATCH", "/api/v1/spool/57", (400, {"message": "Unknown extra field nozzle_temp_max."}))
    spoolman_api.update_spool(57, {"extra": {"nozzle_temp_max": '"230"'}})
    assert sm.lines == [("ERROR", "🛑 Spoolman refused a save: it has no field named “nozzle_temp_max”, so every "
                                  "save that uses that field fails. The server log (hub.log) has Spoolman's "
                                  "answer.")], sm.lines


@pytest.mark.parametrize("write", sorted(WRITES))
def test_the_red_line_names_the_refusal_its_own_write_got(sm, write):
    """The review of D1 (A3): the helpers said the line from LAST_SPOOLMAN_ERROR read
    again, a module global another thread's write can replace between the two (a print
    charge's success blanks it). Here another write's success lands at that very moment: a
    line trace blanks the global just before the helper's call of _say_unknown_field. Each
    of the six, since the fix is in each. RED on 212cc0f6: no line."""
    import linecache
    _records(sm)
    verb, path, key, call = WRITES[write]
    src = os.path.normcase(os.path.abspath(spoolman_api.__file__))

    def local(frame, event, arg):
        if event == "line" and "_say_unknown_field(" in linecache.getline(frame.f_code.co_filename, frame.f_lineno):
            spoolman_api.LAST_SPOOLMAN_ERROR = None        # another thread's write succeeded
        return local

    def tracer(frame, event, arg):
        if frame.f_code.co_name == write and os.path.normcase(os.path.abspath(frame.f_code.co_filename)) == src:
            return local
        return None

    sm.script(verb, path, (400, {"message": f"Unknown extra field {key}."}))
    before = sys.gettrace()
    sys.settrace(tracer)
    try:
        call()
    finally:
        sys.settrace(before)
    assert sm.lines == [("ERROR", SAVE_LINE.replace("Pre-Box Location (system)", SAID_AS[key]))], sm.lines


def test_a_refused_save_wakes_the_recheck(sm):
    """RED on 71cc0c80: no re-check to wake."""
    wake = getattr(spoolman_api, "_FIELD_RECHECK_WAKE", None)
    assert wake is not None, "spoolman_api._FIELD_RECHECK_WAKE is missing"
    wake.clear()
    _records(sm)
    sm.script("PATCH", "/api/v1/spool/57", REAL_REFUSAL)
    spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
    assert wake.is_set()
    # Within its 10 minutes the line waits, the wake doesn't (a guard, the check of the
    # review of D1: moved after the 10-minute return, a second refusal woke nothing).
    wake.clear()
    sm.script("PATCH", "/api/v1/spool/57", REAL_REFUSAL)
    spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
    assert wake.is_set(), "a refusal within the 10 minutes still wakes the re-check"
    assert len(sm.lines) == 1, sm.lines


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
    """Its last line says where every field stands. RED on 212cc0f6: no ✅ after a pass
    that said something (the review of D1)."""
    pending = _start_down(sm)
    sm.drop("vendor", "website")
    sm.unreachable = True
    waits, reads = [], []

    def wait(seconds):
        waits.append(seconds)
        reads.append(len(sm.gets))
        if len(waits) == 2:
            sm.unreachable = False
        return False

    spoolman_api.recheck_fields(pending, waits=(15, 30), wait=wait)
    assert waits == [15, 30]
    # The review of D1 (B4): a down Spoolman's POST raises before the fake records it, so
    # the posts alone couldn't show a try made while it was down. The pass's reads can.
    assert sm.gets[reads[0]:reads[1]] == ["/api/v1/field/spool"], "while Spoolman was down: one read, nothing more"
    assert sm.posts == ["/api/v1/field/vendor/website"]
    assert sm.has("vendor", "website")
    assert sm.lines == [("INFO", f"ℹ️ {AGAIN}it set up 1 of its fields that Spoolman didn't have: Vendor Website."),
                        ("INFO", DONE)], sm.lines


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
    """RED on 9ad1caeb: nothing said what sets it up (the check of the review of D1)."""
    pending = _start_down(sm)
    sm.drop("filament", "slicer_profile")
    spoolman_api.recheck_fields(pending, waits=(0,), wait=lambda s: False)
    assert sm.lines == [("ERROR", f"🛑 {AGAIN}1 of its fields wasn't set up in Spoolman, so every save that uses "
                                  f"it fails: Slicer Profile (FCC can't add it: the update's setup script does). "
                                  f"{SCRIPT_TAIL}")]
    assert "/api/v1/field/filament/slicer_profile" not in sm.posts, "FCC never sets up a setup-script field"


def test_a_lost_answer_on_the_recheck_is_tried_again(sm):
    """RED on 212cc0f6: no ✅ after a pass that said something (the review of D1)."""
    pending = _start_down(sm)
    sm.drop("vendor", "website")
    sm.script("POST", "/api/v1/field/vendor/website", SLOW)
    waits, unchecked = [], []

    def wait(seconds):
        waits.append(seconds)
        unchecked.append([item[2] for item in spoolman_api.fields_unchecked()])

    spoolman_api.recheck_fields(pending, waits=(0, 5), wait=wait)
    assert waits == [0, 5], "a second pass for the field whose answer was lost"
    assert unchecked[1] == ["website"], "after the first pass, only it waits"
    assert spoolman_api.fields_unchecked() == []
    assert sm.has("vendor", "website")
    assert sm.lines == [("INFO", f"ℹ️ {AGAIN}it set up 1 of its fields that Spoolman didn't have: Vendor Website."),
                        ("INFO", DONE)], sm.lines


class _NoPause:
    """_FIELD_RECHECK_WAKE for a test: no pause, and the re-check stopped (raised into its
    own except) after a few passes, so one that never settles can't hang the run."""

    def __init__(self, passes=3):
        self.calls, self.passes = 0, passes

    def wait(self, seconds=None):
        self.calls += 1
        if self.calls > self.passes:
            raise RuntimeError("the re-check didn't settle")
        return False

    def clear(self):
        pass

    def set(self):
        pass

    def is_set(self):
        return False


def _recheck_as_started(monkeypatch, passes=3):
    """start_field_recheck as app.py's __main__ calls it after FCC's start, its thread run
    in place and its pauses skipped."""

    class Thread:
        def __init__(self, target=None, args=(), kwargs=None, name=None, daemon=None):
            self.target, self.args, self.kwargs = target, args, kwargs or {}

        def start(self):
            self.target(*self.args, **self.kwargs)

    monkeypatch.setattr(spoolman_api, "threading", types.SimpleNamespace(Thread=Thread))
    monkeypatch.setattr(spoolman_api, "_FIELD_RECHECK_WAKE", _NoPause(passes))
    spoolman_api.start_field_recheck()


# A field FCC's start finds not set up: one only the update's setup script adds (the update
# failed), or one FCC adds itself that Spoolman refused (the check of the review of D1: with
# only the first here, the start could stop keeping the second and no test would see).
START_MISSING = {
    "spool_type": ("spool", "Spool Type (FCC can't add it: the update's setup script does)", SCRIPT_TAIL),
    "bed_temp_max": ("filament", "Bed Temp Max (Spoolman refused it: name too long)", RED_TAIL),
}
TOO_LONG = (422, {"detail": "name too long"})


def _start_missing(sm, key):
    """FCC's start finds `key` not set up, and loses the answer to its register of Vendor
    Website, which landed all the same."""
    entity = START_MISSING[key][0]
    sm.drop(entity, key)
    if key == "bed_temp_max":
        sm.script("POST", "/api/v1/field/filament/bed_temp_max", TOO_LONG, TOO_LONG)
    sm.drop("vendor", "website")
    sm.script("POST", "/api/v1/field/vendor/website", SLOW)
    spoolman_api.ensure_required_extras()
    assert [c for c, _m in sm.lines] == ["INFO", "ERROR"], sm.lines
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == [key], "kept for the re-check"
    sm.fields["vendor"].append({"key": "website", "name": "Vendor Website", "field_type": "text"})
    sm.lines.clear()
    sm.errors.clear()


@pytest.mark.parametrize("key", sorted(START_MISSING))
def test_the_recheck_ends_red_while_a_field_the_start_found_missing_still_is(sm, monkeypatch, key):
    """The review of D1 (both reviewers): the re-check looked only at the fields the start
    couldn't check, so here its ✅ "every one of its fields was set up" sat on top of the
    start's red line while every save carrying Spool Type still failed. Once every field it
    waited on is checked, it looks again at those found missing, so its last line says
    where every field stands. RED on 212cc0f6: the ✅. Bed Temp Max, FCC's own field that
    Spoolman refused, is a guard (the check of the review of D1); Spool Type's line is RED
    on 9ad1caeb too, which said nothing of the update."""
    _start_missing(sm, key)
    _recheck_as_started(monkeypatch)
    _entity, named, tail = START_MISSING[key]
    assert sm.lines == [("ERROR", f"🛑 {AGAIN}1 of its fields wasn't set up in Spoolman, so every save that uses "
                                  f"it fails: {named}. {tail}")], sm.lines
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == [key]


@pytest.mark.parametrize("key", sorted(START_MISSING))
def test_the_recheck_says_so_once_a_field_the_start_found_missing_is_there(sm, monkeypatch, key):
    """The update's setup script ran again meanwhile (or Spoolman took the field): every
    field is set up, and the ✅ says so over the start's red line, which no longer holds."""
    _start_missing(sm, key)
    sm.fields = _everything()
    _recheck_as_started(monkeypatch)
    assert sm.lines == [("INFO", DONE)], sm.lines
    # Its record of what isn't set up is kept current too (a guard, the check of the review
    # of D1: nothing here read it, so the re-check could have left the start's in place).
    assert spoolman_api._FIELD_RECHECK["missing"] == []


def test_a_field_a_middle_pass_finds_missing_is_named_again_at_the_end(sm, monkeypatch):
    """A guard (the check of the review of D1). FCC starts with Spool Type missing and the
    answers to its registers of Pre-Box Location and Vendor Website lost. The re-check's
    first pass finds Vendor Website refused (its red line names it, and only it: the
    start's Spool Type waits for the end, said once) while Pre-Box Location's answer is
    lost again; the second sets Pre-Box Location up, then looks again at both found
    missing. Without the first pass's finds kept for the end, that last line left Vendor
    Website out (and with no start-missing field, a ✅ sat on its red line). RED on
    9ad1caeb only for that line's end, "Restarting FCC tries again", over Spool Type."""
    sm.drop("spool", "spool_type")
    sm.drop("spool", "fcc_pre_box_location")
    sm.drop("vendor", "website")
    sm.script("POST", "/api/v1/field/spool/fcc_pre_box_location", SLOW, SLOW)
    sm.script("POST", "/api/v1/field/vendor/website", SLOW, TOO_LONG, TOO_LONG)
    spoolman_api.ensure_required_extras()
    assert [item[2] for item in spoolman_api.fields_unchecked()] == ["fcc_pre_box_location", "website"]
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == ["spool_type"]
    sm.lines.clear()
    _recheck_as_started(monkeypatch)
    assert sm.lines == [
        ("ERROR", f"🛑 {AGAIN}1 of its fields wasn't set up in Spoolman, so every save that uses it fails: Vendor "
                  f"Website (Spoolman refused it: name too long). {RED_TAIL}"),
        ("INFO", f"ℹ️ {AGAIN}it set up 1 of its fields that Spoolman didn't have: Pre-Box Location (system)."),
        ("ERROR", f"🛑 {AGAIN}2 of its fields weren't set up in Spoolman, so every save that uses one of them fails: "
                  f"Spool Type (FCC can't add it: the update's setup script does); Vendor Website (Spoolman "
                  f"refused it: name too long). {BOTH_TAIL}"),
    ], sm.lines
    assert spoolman_api.fields_unchecked() == []
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == ["spool_type", "website"]


def test_a_lost_answer_in_the_last_passs_look_again_is_tried_again_and_named_once(sm, monkeypatch):
    """A guard (the check of the review of D1). FCC starts with Bed Temp Max refused and
    Vendor Website's answer lost. The re-check's first pass sets Vendor Website up, then
    looks again at Bed Temp Max, whose answer is lost this time: it waits for another pass,
    which finds it refused and names it once. Kept on the list it was looked at from as
    well, it was named twice ("Bed Temp Max, Bed Temp Max")."""
    sm.drop("filament", "bed_temp_max")
    sm.drop("vendor", "website")
    sm.script("POST", "/api/v1/field/filament/bed_temp_max", TOO_LONG, SLOW, TOO_LONG, TOO_LONG)
    sm.script("POST", "/api/v1/field/vendor/website", SLOW)
    spoolman_api.ensure_required_extras()
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == ["bed_temp_max"]
    sm.lines.clear()
    _recheck_as_started(monkeypatch)
    assert sm.lines == [
        ("INFO", f"ℹ️ {AGAIN}it set up 1 of its fields that Spoolman didn't have: Vendor Website."),
        ("ERROR", f"🛑 {AGAIN}1 of its fields wasn't set up in Spoolman, so every save that uses it fails: Bed "
                  f"Temp Max (Spoolman refused it: name too long). {RED_TAIL}"),
    ], sm.lines
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == ["bed_temp_max"]


def test_a_refused_save_cuts_the_rechecks_pause_short(sm, monkeypatch):
    """A save refused for a field Spoolman doesn't know means Spoolman is answering: the
    re-check stops waiting out its pause (60 s here) and checks now. The review of D1 (B10)
    asked for it: every other re-check test passes its own wait. RED on 212cc0f6 only for
    its last line, the ✅, which no pass that said something got there; the wake held."""
    pending = _start_down(sm)
    sm.drop("spool", "fcc_pre_box_location")
    monkeypatch.setattr(spoolman_api, "_FIELD_RECHECK_WAITS_S", (60,))
    _records(sm)
    t = threading.Thread(target=spoolman_api.recheck_fields, args=(pending,), daemon=True)
    t.start()
    try:
        sm.script("PATCH", "/api/v1/spool/57", REAL_REFUSAL)
        spoolman_api.update_spool(57, {"extra": {"fcc_pre_box_location": '"SHELF-2"'}})
        t.join(10)
        assert not t.is_alive(), "the re-check still waited out its 60 s pause"
    finally:
        spoolman_api._FIELD_RECHECK_WAKE.set()
        t.join(10)
    assert sm.has("spool", "fcc_pre_box_location")
    assert ("ERROR", SAVE_LINE) in sm.lines, sm.lines
    assert [line for line in sm.lines if line[0] == "INFO"] == [
        ("INFO", f"ℹ️ {AGAIN}it set up 1 of its fields that Spoolman didn't have: Pre-Box Location (system)."),
        ("INFO", DONE)], sm.lines


def test_start_field_recheck_starts_one_thread_and_only_with_something_to_check(monkeypatch):
    started, ran = [], []

    class Thread:                       # runs its target at start(), and says how it was made
        def __init__(self, target=None, args=(), kwargs=None, name=None, daemon=None):
            self.target, self.args, self.kwargs, self.name, self.daemon = target, args, kwargs or {}, name, daemon

        def start(self):
            started.append((self.name, self.daemon))
            self.target(*self.args, **self.kwargs)

    monkeypatch.setattr(spoolman_api, "threading", types.SimpleNamespace(Thread=Thread))
    monkeypatch.setattr(spoolman_api, "_FIELD_RECHECK", {"started": False, "unchecked": [], "missing": []})
    monkeypatch.setattr(spoolman_api, "recheck_fields",
                        lambda items, missing=None, **kw: ran.append((list(items), list(missing or []))))
    spoolman_api.start_field_recheck()
    assert started == [] and spoolman_api._FIELD_RECHECK["started"] is False, "nothing to check: no thread"
    item = ("add", "vendor", "website", "Vendor Website", "text")
    gone = ("check", "spool", "spool_type", "Spool Type", "choice")
    spoolman_api._FIELD_RECHECK["unchecked"] = [item]
    spoolman_api._FIELD_RECHECK["missing"] = [gone]
    spoolman_api.start_field_recheck()
    # The review of D1: the fields the start found missing go along, for its last pass.
    # RED on 212cc0f6: they stayed behind.
    assert started == [("fcc-field-recheck", True)] and ran == [([item], [gone])], ran
    assert spoolman_api._FIELD_RECHECK["started"] is True
    spoolman_api.start_field_recheck()
    assert len(started) == 1, "once per process"


def _ast_path(root, target):
    """[(node, field), …] from `root` down to `target`, or None."""
    for field, value in ast.iter_fields(root):
        for child in (value if isinstance(value, list) else [value]):
            if child is target:
                return [(root, field)]
            if isinstance(child, ast.AST):
                below = _ast_path(child, target)
                if below is not None:
                    return [(root, field)] + below
    return None


def test_fccs_field_setup_and_recheck_run_only_in_the_serving_process():
    """Nothing starts a thread at import (CLAUDE.md, the backend module map's rules), and
    with the dev reloader only its child serves pages. The review of D1: the start's lines
    about its fields were written in the reloader's parent too (to an Activity Log no page
    reads, and every server-log line twice), and the old check here read app.py's text in
    order, so it couldn't see the serving `if` (the call moved out of it passed). Read as
    Python now. RED on 212cc0f6: ensure_required_extras and
    ensure_filament_attributes_cleaned ran before that `if`, in both processes."""
    import app  # noqa: F401  (its import runs no __main__)
    assert spoolman_api._FIELD_RECHECK["started"] is False
    assert not any(t.name == "fcc-field-recheck" for t in threading.enumerate())
    src = (REPO / "inventory-hub" / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    mains = [n for n in tree.body if isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'"]
    assert len(mains) == 1, "one __main__ block"
    serving = [n for n in ast.walk(mains[0]) if isinstance(n, ast.If) and "WERKZEUG_RUN_MAIN" in ast.unparse(n.test)]
    assert len(serving) == 1, "one serving-process `if`"
    inside = {id(n) for stmt in serving[0].body for n in ast.walk(stmt)}
    calls = {}
    for n in ast.walk(mains[0]):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and ast.unparse(n.func.value) in ("spoolman_api", "app"):
            calls.setdefault(n.func.attr, []).append((n.lineno, id(n) in inside, n))
    lines = []
    for name in ("ensure_required_extras", "ensure_filament_attributes_cleaned", "start_field_recheck"):
        assert src.count(f"spoolman_api.{name}(") == 1, name
        assert len(calls.get(name, [])) == 1, (name, calls.get(name))
        line, served, node = calls[name][0]
        assert served, f"{name} runs outside the serving process's `if`"
        # And there whatever else happens (a guard, the check of the review of D1): inside
        # a `try` of its own at most, never under another `if`, a loop or an `except`.
        path = _ast_path(serving[0], node)
        assert path[0][1] == "body" and all(
            (isinstance(n, ast.Try) and field == "body") or (isinstance(n, ast.Expr) and field == "value")
            for n, field in path[1:]), (name, [(type(n).__name__, field) for n, field in path])
        lines.append(line)
    assert lines == sorted(lines) and lines[-1] < calls["run"][0][0], "set up, cleaned, re-checked, then served"
    for py in (REPO / "inventory-hub").glob("*.py"):
        if py.name not in ("app.py", "spoolman_api.py"):
            assert "start_field_recheck" not in py.read_text(encoding="utf-8"), py.name
