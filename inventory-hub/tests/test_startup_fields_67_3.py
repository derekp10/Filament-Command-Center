"""Group 67.3 (D1, Derek's call): when FCC starts and one of FCC's fields isn't set up
in Spoolman, the Activity Log says so.

Spoolman refuses a save that carries an extra field it doesn't know. FCC sets up the
fields it can add itself at every start (spoolman_api.ensure_required_extras, from
app.py's __main__), and dropped each answer: a field Spoolman didn't take was one
hub.log WARNING, so after a release that added a field, with FCC up a few seconds before
Spoolman, every move was refused with "Unknown extra field" and nothing on the dashboard
said why. 67.3 read each answer and wrote ONE WARNING line naming each field by its
label, with why in spoolman_api.refusal_words' words (no address), and a field whose
label Spoolman kept (b). A normal start writes nothing. ensure_extra_field answers True
for a field that is there whatever its label rename did (a rename that got no answer
answered False), and says the rest in spoolman_api.last_field_note().

The review of Group 67 (B2): a field FCC couldn't check (Spoolman didn't answer the
read of its field list, or the register's answer was lost and may have landed) is never
told as missing: a field stays set up once it is.

The revision of D1 at Derek's word (2026-12-07, after the first build: "if we're getting
a notification in the logs, and data isn't being saved, that sounds like the script to
set up/update spoolman with new fields ... failed, and probably should be a bigger issue
and be brought to the attention both in the activity log, and in the server logs"):
  * a field that isn't set up is a red (ERROR) line, written last so it sits on top, and
    an ERROR server-log line for each field with Spoolman's full answer and what FCC sent;
  * FCC also checks the fields only the update's setup script adds (choice fields with
    their choices, among others): one missing is red too, and FCC never posts it;
  * a field FCC set up itself is an INFO line ("it set up 1 of its fields that Spoolman
    didn't have"), only when a read showed it missing;
  * a label Spoolman kept is a WARNING line of its own (saves still work);
  * a field FCC couldn't check is an INFO line, and FCC checks it again once Spoolman
    answers (tests/test_fields_said_67_d1.py has that re-check, a refused save's words
    and the field-list canaries).

The review of D1 (2026-12-07): the kept-label line says "FCC's fields" (Spoolman is the
sentence's subject), a field whose label another kind of record's field shares is named
with the records that carry it, the start keeps the fields it found missing for the
re-check's last pass, and the guards the review asked for.

The check of those fixes (2026-12-07): the red line ends with what puts its fields right,
as the save's line does: a restart for a field FCC adds itself, FCC's update for one only
its setup script adds (the update runs that script, then restarts FCC; no restart alone
sets such a field up), and both when both are missing. And a refused field FCC adds
itself is kept for the re-check's last pass as well.

On the repo's Spoolman fake, with field registration (POST /api/v1/field/<entity>/<key>)
added here. RED on 71cc0c80, on 212cc0f6 (D1 made louder) or on 9ad1caeb (the review of
D1's fixes), where the case says so.
"""
from __future__ import annotations

import copy
import os
import re
import sys
from urllib.parse import urlsplit

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import spoolman_api  # noqa: E402
import state  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake, _Resp  # noqa: E402

SM = "http://spoolman.test:7913"
OWN = ([("filament", k, n, t) for k, n, t in spoolman_api.REQUIRED_FILAMENT_EXTRAS]
       + [("spool", k, n, t) for k, n, t in spoolman_api.REQUIRED_SPOOL_EXTRAS]
       + [("vendor", k, n, t) for k, n, t in spoolman_api.REQUIRED_VENDOR_EXTRAS])
UNREACHED = requests.exceptions.ConnectionError(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Max retries exceeded with url: /api/v1/field/x "
    "(Caused by NewConnectionError('Failed to establish a new connection: [WinError 10061]'))")
SLOW = requests.exceptions.ReadTimeout(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Read timed out. (read timeout=5)")
START = "When FCC started, "
RED_TAIL = "Restarting FCC tries again; the server log (hub.log) has the details."
CHECKS_AGAIN = "It checks again once Spoolman answers, and says here what it finds."
LABEL_TAIL = "Saves still work: only Spoolman's own label is out of date."
# A setup-script field alone: no restart adds it, FCC's update does (the check of the
# review of D1); with FCC's own fields beside it, the update and then a restart.
SCRIPT_TAIL = "Running FCC's update again sets it up; the server log (hub.log) has the details."
SCRIPT_TAILS = "Running FCC's update again sets them up; the server log (hub.log) has the details."
BOTH_TAIL = ("Running FCC's update again sets up the ones FCC can't add, and FCC tries the others again when "
             "it starts; the server log (hub.log) has the details.")
REAL_ADD_LOG_ENTRY = state.add_log_entry    # the real one, read before any test stands in for it


def _script_fields():
    """FCC's fields that only the update's setup script adds: every one of FCC's fields
    that its start doesn't set up itself."""
    own = {(e, k) for e, k, _n, _t in OWN}
    labels = getattr(spoolman_api, "_FCC_EXTRA_FIELD_LABELS", {})
    return [(e, k, labels.get(e, {}).get(k, k), t)
            for e, keys in spoolman_api._FCC_EXTRA_FIELD_TYPES.items() for k, t in keys.items()
            if (e, k) not in own]


def _fields(own=True, script=True, **renamed):
    out = {}
    for entity, key, name, ftype in (OWN if own else []) + (_script_fields() if script else []):
        out.setdefault(entity, []).append({"key": key, "name": renamed.get(key, name), "field_type": ftype})
    return out


class FieldFake(SpoolmanHTTPFake):
    """The fake, with Spoolman's field registration: a POST adds the field, or
    updates one that is there (its label), and answers the entity's field list."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.posts = []

    def post(self, url, json=None, timeout=None, **kw):  # noqa: A002 (requests' own name)
        path = urlsplit(str(url)).path.rstrip("/")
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


@pytest.fixture
def sm(monkeypatch):
    """A Spoolman with every field the update's setup script adds, and none of the ones
    FCC's start sets up itself (each test says what it starts from)."""
    fake = FieldFake(fields=_fields(own=False))
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    monkeypatch.setattr(spoolman_api.requests, "post", fake.post)
    lines, errors = [], []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: lines.append((category, msg)))
    monkeypatch.setattr(state.logger, "error", lambda msg, *a, **k: errors.append(str(msg)))
    if hasattr(spoolman_api, "_FIELD_RECHECK"):
        monkeypatch.setattr(spoolman_api, "_FIELD_RECHECK", {"started": False, "unchecked": [], "missing": []})
    fake.lines, fake.errors = lines, errors
    return fake


def _registered(fake):
    return {(entity, f["key"]) for entity, fields in fake.fields.items() for f in fields}


def _all_but(sm, *keys):
    """Every field set up but these (entity, key) pairs."""
    sm.fields = _fields()
    for entity, key in keys:
        sm.drop(entity, key)


def test_a_start_sets_up_the_fields_it_can_and_says_so_once(sm):
    """RED on 71cc0c80: nothing said (and four of the fields every move writes weren't
    FCC's to set up)."""
    spoolman_api.ensure_required_extras()
    assert _registered(sm) == {(e, k) for e, k, _, _ in OWN + _script_fields()}
    names = ", ".join(name for _, _, name, _ in OWN)
    assert sm.lines == [("INFO", f"ℹ️ {START}it set up {len(OWN)} of its fields that Spoolman didn't have: "
                                 f"{names}.")], sm.lines
    sm.posts.clear()
    sm.lines.clear()
    spoolman_api.ensure_required_extras()
    assert sm.posts == [] and sm.lines == [], "every field there: nothing posted, nothing said"


def test_a_spoolman_that_isnt_up_yet_is_an_info_line_never_red(sm):
    """RED on 508843bc: hub.log only. RED on ae9e6595 (B2): every field "weren't
    registered". RED on 71cc0c80: a WARNING, and nothing checked again."""
    for entity in ("filament", "spool", "vendor"):
        own = sum(1 for e, *_ in OWN if e == entity)
        script = 1 if any(e == entity for e, *_ in _script_fields()) else 0
        sm.script("GET", f"/api/v1/field/{entity}", *[UNREACHED] * (own + script))
    spoolman_api.ensure_required_extras()
    n = len(OWN) + len(_script_fields())
    assert sm.lines == [("INFO", f"ℹ️ {START}it couldn't check whether {n} of its fields are set up in Spoolman "
                                 f"(FCC couldn't reach Spoolman). {CHECKS_AGAIN}")], sm.lines
    assert "spoolman.test" not in sm.lines[0][1], "no address in what a person reads"
    assert sm.errors == [], "a field FCC couldn't check is no error"


def test_fields_refused_for_different_reasons_are_named_with_each(sm):
    """RED on 508843bc: no line. RED on 71cc0c80: a WARNING."""
    _all_but(sm, ("spool", "fcc_pre_box_location"), ("filament", "bed_temp_max"))
    sm.script("POST", "/api/v1/field/spool/fcc_pre_box_location",
              (400, {"message": "A field named <b>that</b> & more exists"}))
    sm.script("POST", "/api/v1/field/filament/bed_temp_max", (422, {"detail": "name too long"}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("ERROR", (
        f"🛑 {START}2 of its fields weren't set up in Spoolman, so every save that uses one of them fails: "
        "Bed Temp Max (Spoolman refused it: name too long); Pre-Box Location (system) (Spoolman refused it: "
        f"A field named &lt;b&gt;that&lt;/b&gt; &amp; more exists). {RED_TAIL}"))], sm.lines
    assert ("spool", "fcc_pre_box_location") not in _registered(sm)
    # Kept for the re-check's last pass, FCC's own fields as well (a guard, the check of the
    # review of D1: only setup-script fields were seen kept).
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == ["bed_temp_max", "fcc_pre_box_location"]


def test_a_refused_field_is_an_error_in_the_server_log_with_spoolmans_full_answer(sm):
    """So whoever fixes it sees what FCC asked for and what Spoolman said. RED on
    71cc0c80: a WARNING, Spoolman's answer cut to 200 characters, nothing of what FCC
    sent."""
    _all_but(sm, ("spool", "fcc_pre_box_location"))
    long = "that field name is not valid here " + "x" * 400
    sm.script("POST", "/api/v1/field/spool/fcc_pre_box_location", (400, {"message": long}))
    spoolman_api.ensure_required_extras()
    said = [e for e in sm.errors if "spool/fcc_pre_box_location" in e]
    assert len(said) == 1, sm.errors
    line = said[0]
    assert "Pre-Box Location (system)" in line and "isn't set up in Spoolman" in line, line
    assert 'POST /api/v1/field/spool/fcc_pre_box_location {"name": "Pre-Box Location (system)", ' \
           '"field_type": "text"}' in line, line
    assert "HTTP 400" in line and long in line, "Spoolman's whole answer"


def test_the_red_line_reaches_the_server_log_as_an_error_too(sm, monkeypatch):
    """add_log_entry copies an ERROR line into hub.log at ERROR (state.py). The real
    add_log_entry is put back on its own (the review of D1: monkeypatch.undo() also undid
    conftest's isolation of the stores for the rest of the test); its hub.log copy lands in
    the fixture's sm.errors."""
    monkeypatch.setattr(state, "add_log_entry", REAL_ADD_LOG_ENTRY)
    monkeypatch.setattr(state, "RECENT_LOGS", [])
    _all_but(sm, ("vendor", "website"))
    sm.script("POST", "/api/v1/field/vendor/website", (422, {"detail": "name too long"}))
    spoolman_api.ensure_required_extras()
    assert [e["type"] for e in state.RECENT_LOGS] == ["ERROR"], state.RECENT_LOGS
    assert any(e.startswith(f"🛑 {START}1 of its fields wasn't set up in Spoolman") for e in sm.errors), sm.errors


def test_a_setup_script_field_that_isnt_there_is_red_and_never_posted(sm):
    """FCC can't set a choice field up with its choices (the setup script reads them from
    its lists), so it says so and leaves it. RED on 71cc0c80: never checked. RED on
    9ad1caeb: nothing said what sets them up."""
    _all_but(sm, ("spool", "spool_type"), ("filament", "filament_attributes"))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("ERROR", (
        f"🛑 {START}2 of its fields weren't set up in Spoolman, so every save that uses one of them fails: "
        f"Spool Type, Filament Attributes (FCC can't add them: the update's setup script does). {SCRIPT_TAILS}"))], sm.lines
    assert sm.posts == [], "FCC never sets up a setup-script field"
    # The review of D1: kept for the re-check's last pass. RED on 212cc0f6: not kept.
    assert [item[2] for item in spoolman_api._FIELD_RECHECK["missing"]] == ["spool_type", "filament_attributes"]
    attrs = [e for e in sm.errors if "filament/filament_attributes" in e]
    assert attrs == ["FCC's field filament/filament_attributes (Filament Attributes) isn't in Spoolman, and FCC "
                     "doesn't add it itself: setup-and-rebuild/setup_fields.py does, at every update (a choice "
                     "field, with its choices). Spoolman refuses every save that carries it until it is there."], sm.errors


def test_a_register_whose_answer_was_lost_is_info_and_the_refused_one_red(sm):
    """RED on ae9e6595 (B2): a register that may have landed was "wasn't registered".
    RED on 71cc0c80: one WARNING line for both."""
    _all_but(sm, ("spool", "fcc_pre_box_location"), ("vendor", "website"))
    sm.script("POST", "/api/v1/field/spool/fcc_pre_box_location",
              (400, {"message": "A field named <b>that</b> & more exists"}))
    sm.script("POST", "/api/v1/field/vendor/website", SLOW)
    spoolman_api.ensure_required_extras()
    assert sm.lines == [
        ("INFO", f"ℹ️ {START}it couldn't check whether 1 of its fields is set up in Spoolman: Vendor Website "
                 f"(Spoolman didn't answer in time). {CHECKS_AGAIN}"),
        ("ERROR", f"🛑 {START}1 of its fields wasn't set up in Spoolman, so every save that uses it fails: "
                  f"Pre-Box Location (system) (Spoolman refused it: A field named &lt;b&gt;that&lt;/b&gt; &amp; "
                  f"more exists). {RED_TAIL}")], sm.lines
    assert [item[2] for item in spoolman_api.fields_unchecked()] == ["website"], "only it is checked again"
    assert not any("vendor/website" in e for e in sm.errors), "a register whose answer was lost is no error"


def test_a_register_that_never_reached_spoolman_after_a_read_is_red(sm):
    """The read showed the field missing, and the register never reached Spoolman (it
    stopped answering between the two): that field isn't set up, for certain."""
    _all_but(sm, ("vendor", "website"))
    sm.script("POST", "/api/v1/field/vendor/website", UNREACHED)
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("ERROR", f"🛑 {START}1 of its fields wasn't set up in Spoolman, so every save that uses "
                                  f"it fails: Vendor Website (FCC couldn't reach Spoolman). {RED_TAIL}")], sm.lines
    # A guard (the review of D1, B10): its server-log line is an ERROR too.
    assert any("vendor/website" in e and "never reached Spoolman" in e for e in sm.errors), sm.errors


def test_a_field_list_answered_with_an_error_is_one_fcc_couldnt_check(sm):
    """The list answered 503 and the register 503 too: FCC never saw the list, so it
    can't tell. RED on ae9e6595 (B2): no 'unsure', so the line said "wasn't registered"."""
    sm.script("GET", "/api/v1/field/vendor", (503, {"message": "database is locked"}))
    sm.script("POST", "/api/v1/field/vendor/website", (503, {"message": "database is locked"}))
    assert spoolman_api.ensure_extra_field("vendor", "website", "Vendor Website", "text") is False
    note = spoolman_api.last_field_note()
    assert note.get("unsure") is True and "database is locked" in note["why"], note


def test_a_field_list_answered_with_an_error_sends_nothing_and_is_one_fcc_couldnt_check(sm):
    """Group 68's review (B4): with the list answered with an error, FCC can't tell whether
    the field is there, and a bare register would reset the order, unit and default value of
    one that is (Spoolman's POST replaces a field's whole definition). Nothing is sent; the
    start says it couldn't check, and the re-check tries again. RED on ecfdb201: the register
    went out and, landing, said nothing."""
    _all_but(sm)
    sm.script("GET", "/api/v1/field/vendor", (503, {"message": "database is locked"}))
    spoolman_api.ensure_required_extras()
    assert "/api/v1/field/vendor/website" not in sm.posts
    assert sm.lines == [("INFO", f"ℹ️ {START}it couldn't check whether 1 of its fields is set up in Spoolman: "
                                 f"Vendor Website (Spoolman refused it: database is locked). {CHECKS_AGAIN}")], sm.lines
    assert [item[2] for item in spoolman_api.fields_unchecked()] == ["website"]


@pytest.mark.parametrize("body", [{}, "", None, {"fields": [{"key": "website"}]}, [1],
                                  [{"key": "other", "name": "Other"}, "website"]],
                         ids=["empty-object", "empty-string", "null", "object", "a-number", "a-string-entry"])
def test_a_field_list_answered_with_something_else_sends_nothing_and_is_one_fcc_couldnt_check(sm, body):
    """The check of Group 68's review fixes (G2): a 200 whose body isn't a list of field
    records is a list FCC couldn't read, as an error is (B4). An empty object or an empty
    string iterated as a list with nothing in it, so the field read as missing and a bare
    register went out, resetting the order, unit and default of a field that is there; any
    other such body put a Python error in the line a person reads. RED on d8f91436."""
    _all_but(sm)
    sm.script("GET", "/api/v1/field/vendor", (200, body))
    assert spoolman_api.ensure_extra_field("vendor", "website", "Vendor Website", "text") is False
    assert "/api/v1/field/vendor/website" not in sm.posts
    assert spoolman_api.last_field_note() == {"why": "Spoolman's answer couldn't be read.", "unsure": True}


def test_one_field_is_said_in_the_singular(sm):
    _all_but(sm, ("filament", "fcc_stock_excluded"))
    sm.script("POST", "/api/v1/field/filament/fcc_stock_excluded", (503, {"message": "database is locked"}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("ERROR", (
        f"🛑 {START}1 of its fields wasn't set up in Spoolman, so every save that uses it fails: Excluded From Low "
        f"Stock (Spoolman refused it: database is locked). {RED_TAIL}"))], sm.lines


def test_a_label_spoolman_kept_is_a_warning_and_the_field_counts_as_set_up(sm):
    """(b). RED on 508843bc: no line. RED on 212cc0f6: "of its fields" (the review of D1)."""
    sm.fields = _fields(prusament_manufacturing_date="Prusament <Manufacturing> Date")
    sm.script("POST", "/api/v1/field/spool/prusament_manufacturing_date", (500, {"message": "database is locked"}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("WARNING", (
        f"⚠️ {START}Spoolman kept the old label for 1 of FCC's fields: Manufacturing Date (it reads “Prusament "
        f"&lt;Manufacturing&gt; Date” there; Spoolman refused it: database is locked). {LABEL_TAIL}"))], sm.lines
    assert spoolman_api.fields_unchecked() == []


def test_a_label_rename_with_no_answer_is_still_set_up(sm):
    """The field is there, so it is set up whatever the rename did. RED on 508843bc: the
    rename's timeout fell through to the except and answered False."""
    sm.fields = _fields(prusament_length_m="Prusament Length (m)")
    sm.script("POST", "/api/v1/field/spool/prusament_length_m", SLOW)
    assert spoolman_api.ensure_extra_field("spool", "prusament_length_m", "Length (m)", "text") is True
    assert spoolman_api.last_field_note() == {"label_kept": "Prusament Length (m)",
                                              "why": "Spoolman didn't answer in time."}


def test_each_kind_has_its_own_line_and_the_red_one_comes_last(sm):
    """The Activity Log shows its newest line first: the red one is written last, so it
    sits on top. RED on 71cc0c80: one WARNING line for all of them. RED on 212cc0f6: "of
    its fields" (the review of D1); on 9ad1caeb: nothing said what sets up Is Refill."""
    sm.fields = _fields(website="Website")
    for entity, key in (("spool", "fcc_pre_audit_location"), ("filament", "bed_temp_max"), ("spool", "is_refill")):
        sm.drop(entity, key)
    sm.script("POST", "/api/v1/field/spool/fcc_pre_audit_location", SLOW)
    sm.script("POST", "/api/v1/field/vendor/website", (422, {"detail": [{"msg": "name too long"}]}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [
        ("INFO", f"ℹ️ {START}it couldn't check whether 1 of its fields is set up in Spoolman: Pre-Audit Location "
                 f"(system) (Spoolman didn't answer in time). {CHECKS_AGAIN}"),
        ("INFO", f"ℹ️ {START}it set up 1 of its fields that Spoolman didn't have: Bed Temp Max."),
        ("WARNING", f"⚠️ {START}Spoolman kept the old label for 1 of FCC's fields: Vendor Website (it reads "
                    f"“Website” there; Spoolman refused it: name too long). {LABEL_TAIL}"),
        ("ERROR", f"🛑 {START}1 of its fields wasn't set up in Spoolman, so every save that uses it fails: Is "
                  f"Refill (FCC can't add it: the update's setup script does). {SCRIPT_TAIL}"),
    ], sm.lines


def test_a_stand_in_that_answers_none_says_nothing(sm, monkeypatch):
    """A test's stand-in for ensure_extra_field answers None and leaves no note: neither
    set up nor not, so no line and nothing to check again."""
    _all_but(sm)
    monkeypatch.setattr(spoolman_api, "ensure_extra_field", lambda entity, key, name, ftype: None)
    spoolman_api.ensure_required_extras()
    assert sm.lines == []
    assert spoolman_api.fields_unchecked() == []


def test_a_label_two_kinds_of_record_share_is_named_with_the_records_that_carry_it(sm):
    """Needs Label Print is a spool field and a filament field, each set up by the update's
    setup script alone. RED on 212cc0f6: "Needs Label Print, Needs Label Print"; on
    9ad1caeb: nothing said what sets them up."""
    _all_but(sm, ("spool", "needs_label_print"), ("filament", "needs_label_print"))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("ERROR", (
        f"🛑 {START}2 of its fields weren't set up in Spoolman, so every save that uses one of them fails: "
        f"Needs Label Print on spools, Needs Label Print on filaments (FCC can't add them: the update's setup "
        f"script does). {SCRIPT_TAILS}"))], sm.lines


def test_a_field_fcc_adds_and_one_only_the_setup_script_adds_are_named_with_each(sm):
    """CLAUDE.md's example, word for word: FCC's update sets up the field only its setup
    script adds, and FCC tries the one it adds itself again when it starts. RED on
    9ad1caeb: "Restarting FCC tries again", which sets up no Spool Type (the check of the
    review of D1)."""
    _all_but(sm, ("filament", "bed_temp_max"), ("spool", "spool_type"))
    sm.script("POST", "/api/v1/field/filament/bed_temp_max", (422, {"detail": "name too long"}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("ERROR", (
        f"🛑 {START}2 of its fields weren't set up in Spoolman, so every save that uses one of them fails: "
        f"Bed Temp Max (Spoolman refused it: name too long); Spool Type (FCC can't add it: the update's setup "
        f"script does). {BOTH_TAIL}"))], sm.lines


def test_setup_script_fields_whose_list_couldnt_be_read_are_info_never_red(sm):
    """The review of Group 67 (B2), for the fields only the setup script adds: with the
    filament field list answering 503, FCC can't tell whether its filament fields of that
    kind are there, and most likely they are. One INFO line naming the reason (Spoolman's
    words, escaped), no ERROR line, and those fields left for the re-check. A guard (the
    review of D1, B6 and B10): counted as missing, this goes red. Since Group 68's review
    (B4) FCC's own filament fields, which each read the same list first, are fields it
    couldn't check too: nothing is sent for them (a bare register would reset a field's
    order, unit and default value)."""
    _all_but(sm)
    own = [k for e, k, _n, _t in OWN if e == "filament"]   # each reads the list before its register
    sm.script("GET", "/api/v1/field/filament", *[(503, {"message": "db <b>locked</b> & busy"})] * (len(own) + 1))
    spoolman_api.ensure_required_extras()
    script = [k for e, k, _n, _t in _script_fields() if e == "filament"]
    assert len(script) > 3, "the line names its reason, not its fields"
    assert not [p for p in sm.posts if p.startswith("/api/v1/field/filament/")], sm.posts
    assert sm.lines == [("INFO", (
        f"ℹ️ {START}it couldn't check whether {len(own) + len(script)} of its fields are set up in Spoolman "
        f"(Spoolman refused it: db &lt;b&gt;locked&lt;/b&gt; &amp; busy). {CHECKS_AGAIN}"))], sm.lines
    assert sm.errors == [], "a field FCC couldn't check is no error"
    assert [item[2] for item in spoolman_api.fields_unchecked()] == own + script
