"""Group 67.3 (D1, Derek's call, built on its default: (a) with (b)): when FCC starts
and Spoolman won't register one of FCC's fields, the Activity Log says so, in one line.

Spoolman refuses a save that carries an extra field it doesn't know. FCC registers its
ten at every start (spoolman_api.ensure_required_extras, from app.py's __main__), and
dropped each answer: a field Spoolman didn't take was one hub.log WARNING, so after a
release that added a field, with FCC up a few seconds before Spoolman, every move was
refused with "Unknown extra field" and nothing on the dashboard said why. Now it reads
each answer and writes ONE WARNING line naming each field by its label, with why in
spoolman_api.refusal_words' words (no address), and a field whose label Spoolman kept
(b). A normal start writes nothing. ensure_extra_field answers True for a field that
is there whatever its label rename did (a rename that got no answer answered False),
and says the rest in spoolman_api.last_field_note(). The write-site canary's
ALLOWED_DISCARDS entry for these three calls is gone (tests/test_spoolman_write_sites.py).

The review of Group 67 (B2): a field FCC couldn't check (Spoolman didn't answer the
read of its field list, or the register's answer was lost and may have landed) is never
told as unregistered. With FCC started before Spoolman (the case D1 was built for) the
line said all ten "weren't registered", and that saves carrying them are refused, though
every one had been registered for months: a field stays registered once it is. Such a
field is said apart: FCC couldn't tell, and what to do if a save is refused. Only a
register Spoolman refused, or one that never reached it, after a read that showed the
field missing, is "wasn't registered".

On the repo's Spoolman fake, with field registration (POST /api/v1/field/<entity>/<key>)
added here. RED on 508843bc where the case says so, and on ae9e6595 (the branch before
the review) where it says so.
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
ALL = ([("filament", k, n, t) for k, n, t in spoolman_api.REQUIRED_FILAMENT_EXTRAS]
       + [("spool", k, n, t) for k, n, t in spoolman_api.REQUIRED_SPOOL_EXTRAS]
       + [("vendor", k, n, t) for k, n, t in spoolman_api.REQUIRED_VENDOR_EXTRAS])
UNREACHED = requests.exceptions.ConnectionError(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Max retries exceeded with url: /api/v1/field/x "
    "(Caused by NewConnectionError('Failed to establish a new connection: [WinError 10061]'))")
SLOW = requests.exceptions.ReadTimeout(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Read timed out. (read timeout=5)")
TAIL = "Spoolman refuses a save that carries one until FCC registers it at its next start."
UNSURE = ("A field stays registered once it is, so only one new in this version of FCC can be missing: if a "
          "save is refused with “Unknown extra field”, restart FCC once Spoolman answers.")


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


def _all_registered(**renamed):
    out = {}
    for entity, key, name, ftype in ALL:
        out.setdefault(entity, []).append({"key": key, "name": renamed.get(key, name), "field_type": ftype})
    return out


@pytest.fixture
def sm(monkeypatch):
    fake = FieldFake()
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    monkeypatch.setattr(spoolman_api.requests, "post", fake.post)
    lines = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: lines.append((category, msg)))
    fake.lines = lines
    return fake


def _registered(fake):
    return {(entity, f["key"]) for entity, fields in fake.fields.items() for f in fields}


def test_a_normal_start_registers_every_field_and_says_nothing(sm):
    spoolman_api.ensure_required_extras()
    assert _registered(sm) == {(e, k) for e, k, _, _ in ALL}
    assert sm.lines == []
    sm.posts.clear()
    spoolman_api.ensure_required_extras()
    assert sm.posts == [] and sm.lines == [], "every field there: nothing posted, nothing said"


def test_a_spoolman_that_isnt_up_yet_is_one_line_saying_fcc_couldnt_tell(sm):
    """RED on 508843bc: hub.log only. RED on ae9e6595 (B2): every field "weren't
    registered", and saves carrying one refused, though FCC never read the list."""
    for entity in ("filament", "spool", "vendor"):
        n = sum(1 for e, *_ in ALL if e == entity)
        sm.script("GET", f"/api/v1/field/{entity}", *[UNREACHED] * n)
    spoolman_api.ensure_required_extras()
    names = ", ".join(name for _, _, name, _ in ALL)
    assert sm.lines == [("WARNING", f"⚠️ When FCC started, it couldn't tell whether {len(ALL)} of its fields "
                                    f"are registered in Spoolman: {names} (FCC couldn't reach Spoolman). "
                                    f"{UNSURE}")], sm.lines
    assert "registered in Spoolman:" in sm.lines[0][1] and "weren't registered" not in sm.lines[0][1]
    assert "spoolman.test" not in sm.lines[0][1], "no address in what a person reads"


def test_fields_refused_for_different_reasons_are_named_with_each(sm):
    """RED on 508843bc: no line."""
    sm.script("POST", "/api/v1/field/spool/fcc_pre_box_location",
              (400, {"message": "A field named <b>that</b> & more exists"}))
    sm.script("POST", "/api/v1/field/filament/bed_temp_max", (422, {"detail": "name too long"}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("WARNING", (
        "⚠️ When FCC started, 2 of FCC's fields weren't registered in Spoolman: Bed Temp Max (Spoolman "
        "refused it: name too long); Pre-Box Location (system) (Spoolman refused it: A field named "
        f"&lt;b&gt;that&lt;/b&gt; &amp; more exists). {TAIL}"))], sm.lines
    assert ("spool", "fcc_pre_box_location") not in _registered(sm)
    assert ("filament", "nozzle_temp_max") in _registered(sm), "the rest were registered"


def test_a_register_whose_answer_was_lost_is_one_fcc_couldnt_tell(sm):
    """RED on ae9e6595 (B2): a register that may have landed was "wasn't registered"."""
    sm.script("POST", "/api/v1/field/spool/fcc_pre_box_location",
              (400, {"message": "A field named <b>that</b> & more exists"}))
    sm.script("POST", "/api/v1/field/vendor/website", SLOW)
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("WARNING", (
        "⚠️ When FCC started, 1 of FCC's fields wasn't registered in Spoolman: Pre-Box Location (system) "
        "(Spoolman refused it: A field named &lt;b&gt;that&lt;/b&gt; &amp; more exists). "
        f"{TAIL} FCC couldn't tell whether 1 of its fields is registered in Spoolman: Vendor Website "
        f"(Spoolman didn't answer in time). {UNSURE}"))], sm.lines


def test_a_register_that_never_reached_spoolman_after_a_read_is_not_registered(sm):
    """The read showed the field missing, and the register never reached Spoolman (it
    stopped answering between the two): that field isn't registered, for certain."""
    sm.script("POST", "/api/v1/field/vendor/website", UNREACHED)
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("WARNING", (
        "⚠️ When FCC started, 1 of FCC's fields wasn't registered in Spoolman: Vendor Website "
        f"(FCC couldn't reach Spoolman). {TAIL}"))], sm.lines


def test_a_field_list_answered_with_an_error_is_one_fcc_couldnt_check(sm):
    """The list answered 503 and the register 503 too: FCC never saw the list, so it
    can't tell. RED on ae9e6595 (B2): no 'unsure', so the line said "wasn't registered"."""
    sm.script("GET", "/api/v1/field/vendor", (503, {"message": "database is locked"}))
    sm.script("POST", "/api/v1/field/vendor/website", (503, {"message": "database is locked"}))
    assert spoolman_api.ensure_extra_field("vendor", "website", "Vendor Website", "text") is False
    note = spoolman_api.last_field_note()
    assert note.get("unsure") is True and "database is locked" in note["why"], note


def test_a_field_list_answered_with_an_error_then_a_register_that_lands_is_registered(sm):
    sm.script("GET", "/api/v1/field/vendor", (503, {"message": "database is locked"}))
    spoolman_api.ensure_required_extras()
    assert ("vendor", "website") in _registered(sm)
    assert sm.lines == []


def test_one_field_is_said_in_the_singular(sm):
    sm.script("POST", "/api/v1/field/filament/fcc_stock_excluded", (503, {"message": "database is locked"}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("WARNING", (
        "⚠️ When FCC started, 1 of FCC's fields wasn't registered in Spoolman: Excluded From Low Stock "
        f"(Spoolman refused it: database is locked). {TAIL}"))], sm.lines


def test_a_label_spoolman_kept_is_said_and_the_field_counts_as_registered(sm):
    """(b). RED on 508843bc: no line."""
    sm.fields = _all_registered(prusament_manufacturing_date="Prusament <Manufacturing> Date")
    sm.script("POST", "/api/v1/field/spool/prusament_manufacturing_date", (500, {"message": "database is locked"}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("WARNING", (
        "⚠️ When FCC started, Spoolman kept the old label for 1 of FCC's fields: Manufacturing Date (it "
        "reads “Prusament &lt;Manufacturing&gt; Date” there; Spoolman refused it: database is "
        "locked). Saves still work: only Spoolman's own label is out of date."))], sm.lines


def test_a_label_rename_with_no_answer_is_still_registered(sm):
    """The field is there, so it is registered whatever the rename did. RED on
    508843bc: the rename's timeout fell through to the except and answered False."""
    sm.fields = _all_registered(prusament_length_m="Prusament Length (m)")
    sm.script("POST", "/api/v1/field/spool/prusament_length_m", SLOW)
    assert spoolman_api.ensure_extra_field("spool", "prusament_length_m", "Length (m)", "text") is True
    assert spoolman_api.last_field_note() == {"label_kept": "Prusament Length (m)",
                                              "why": "Spoolman didn't answer in time."}


def test_both_kinds_go_in_the_one_line(sm):
    sm.fields = _all_registered(website="Website")
    sm.fields["spool"] = [f for f in sm.fields["spool"] if f["key"] != "fcc_pre_audit_location"]
    sm.script("POST", "/api/v1/field/spool/fcc_pre_audit_location", SLOW)
    sm.script("POST", "/api/v1/field/vendor/website", (422, {"detail": [{"msg": "name too long"}]}))
    spoolman_api.ensure_required_extras()
    assert sm.lines == [("WARNING", (
        "⚠️ When FCC started, it couldn't tell whether 1 of its fields is registered in Spoolman: "
        f"Pre-Audit Location (system) (Spoolman didn't answer in time). {UNSURE} Spoolman kept the old "
        "label for 1 of FCC's fields: Vendor Website (it reads “Website” there; Spoolman refused it: "
        "name too long). Saves still work: only Spoolman's own label is out of date."))], sm.lines


def test_a_stand_in_that_answers_none_says_nothing(sm, monkeypatch):
    """A test's stand-in for ensure_extra_field (tests/test_wizard.py's) answers None and
    leaves no note: neither registered nor not, so no line."""
    monkeypatch.setattr(spoolman_api, "ensure_extra_field", lambda entity, key, name, ftype: None)
    spoolman_api.ensure_required_extras()
    assert sm.lines == []
