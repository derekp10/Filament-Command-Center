"""The review of Group 67 (B1, B4, B6): a write whose answer was lost may have landed, so it
is never told as one that didn't.

- B1. A create whose answer was lost (a read timeout, a dropped connection, an answer that
  isn't JSON, or a yes with no record in it: spoolman_api.write_may_have_landed) said
  "Couldn't create the filament: Spoolman didn't answer in time.", and a person created it
  again: two filaments, two manufacturers, two spools. Each create door now says FCC
  couldn't tell whether it was created (`may_have_saved`), and what to do before trying
  again. The Add wizard keeps Create off after such an answer, and after one that made the
  filament but no spool (`filament_made`), as it does after a create that got no answer
  at all (Group 66.9 review round 4): pressed again, either made a second filament.
- B4. /api/update_filament and the manufacturer edit said "Spoolman rejected update" for a
  write whose answer was lost and whose read-back didn't settle it (Group 67.3's C6): it
  may yet land. They say FCC couldn't tell, with one WARNING Activity Log line. A write FCC
  never sent (its own refusal, or Spoolman unreachable) is said in words, never as
  Spoolman's refusal and never with Spoolman's address.
- B6. Edit Filament's new-manufacturer failure doubled its words ("Couldn't create vendor
  "X": Couldn't create manufacturer "X": …"); it shows the server's own.

RED on ae9e6595 (the branch before the review) where the case says so.
"""
from __future__ import annotations

import pytest

import spoolman_api
from edit_filament_harness import filament, open_form, save
from test_create_words_67_5 import (REFUSED, REFUSED_WORDS, UNREACHED, _refuses, _spools,  # noqa: F401
                                    _wizard, client, hub, lines)
from test_review5_wizard_66_9 import LOCK_WORDS, _creates, _save_off_and_locked, _status
from test_vendor_windows_66_1_js import BRAND, ef  # noqa: F401  (the fixture)
from test_wizard_price_mark_54_8 import _open_new_spool, wiz  # noqa: F401  (the fixture)

LOST = "HTTPConnectionPool(host='192.168.1.29', port=7913): Read timed out. (read timeout=5)"
LOST_WORDS = "Spoolman didn't answer in time."


# --- B1: the create doors --------------------------------------------------------------------

def test_a_filament_create_whose_answer_was_lost_says_fcc_couldnt_tell(client, monkeypatch, hub):
    """RED on ae9e6595: "Couldn't create the filament: Spoolman didn't answer in time.","""
    monkeypatch.setattr(spoolman_api, "create_filament", _refuses(LOST))
    r = client.post("/api/create_filament", json={"data": {"material": "PLA", "name": "X"}})
    assert r.status_code == 502
    assert r.get_json() == {"success": False, "may_have_saved": True,
                            "msg": f"FCC couldn't tell whether the filament was created: {LOST_WORDS} "
                                   "Search for it before creating it again."}
    assert any(LOST in line for _, line in hub), "hub.log keeps the raw text"


def test_a_filament_create_answered_yes_with_no_record_may_have_landed(client, monkeypatch):
    """RED on ae9e6595: "Spoolman didn't create it, and gave no reason." for a yes."""
    def create(data):
        spoolman_api.LAST_SPOOLMAN_ERROR = None
        return {"name": "X"}
    monkeypatch.setattr(spoolman_api, "create_filament", create)
    body = client.post("/api/create_filament", json={"data": {"material": "PLA"}}).get_json()
    assert body["may_have_saved"] is True, body
    assert body["msg"] == ("FCC couldn't tell whether the filament was created: Spoolman answered, but with "
                           "no filament in its answer. Search for it before creating it again."), body


def test_a_filament_create_spoolman_refused_or_never_got_is_still_not_created(client, monkeypatch):
    for raw, words in ((REFUSED, f"{REFUSED_WORDS}."), (UNREACHED, "FCC couldn't reach Spoolman.")):
        monkeypatch.setattr(spoolman_api, "create_filament", _refuses(raw))
        r = client.post("/api/create_filament", json={"data": {"material": "PLA"}})
        assert r.status_code == 500
        assert r.get_json() == {"success": False, "msg": f"Couldn't create the filament: {words}"}


def test_a_vendor_create_whose_answer_was_lost_says_a_second_try_finds_it(client, monkeypatch):
    """RED on ae9e6595: 'Couldn't create manufacturer "Sunlu": Spoolman didn't answer in time.'"""
    monkeypatch.setattr(spoolman_api, "read_vendor_list", lambda: ([], None))
    monkeypatch.setattr(spoolman_api, "create_vendor", _refuses(LOST))
    r = client.post("/api/vendors", json={"name": "Sunlu"})
    assert r.status_code == 502
    assert r.get_json() == {"success": False, "may_have_saved": True, "msg": (
        f'FCC couldn\'t tell whether manufacturer "Sunlu" was created: {LOST_WORDS} Try again in a '
        "minute: if it was created, FCC finds it then instead of making a second.")}


# --- B1: the Add wizard's create -------------------------------------------------------------

def test_a_wizard_filament_whose_answer_was_lost_makes_no_spool_and_says_so(client, monkeypatch, lines):
    """RED on ae9e6595: "Couldn't create the filament: Spoolman didn't answer in time." """
    monkeypatch.setattr(spoolman_api, "create_filament", _refuses(LOST))
    calls = []
    monkeypatch.setattr(spoolman_api, "create_spool", lambda payload: calls.append(payload))
    body = _wizard(client, filament_data={"material": "PLA", "name": "X"}, spool_data={"location": ""})
    words = (f"FCC couldn't tell whether the filament was created: {LOST_WORDS} Search for it before creating "
             "it again: if it is there, choose it under Existing Filament to add its spools.")
    assert body == {"success": False, "may_have_saved": True, "msg": words}, body
    assert calls == []
    assert lines == [("WARNING", "⚠️ Wizard: " + words)], lines


def test_wizard_spools_whose_answers_were_lost_say_fcc_couldnt_tell(client, monkeypatch, lines):
    """RED on ae9e6595: "No spool was created: Spoolman didn't answer in time." """
    monkeypatch.setattr(spoolman_api, "create_spool", _spools(LOST, LOST))
    body = _wizard(client, filament_id=9, spool_data={"location": ""}, quantity=2)
    words = (f"FCC couldn't tell whether the 2 new spools were created: {LOST_WORDS} Search for filament #9's "
             "spools before adding more, so none is made twice.")
    assert body == {"success": False, "may_have_saved": True, "filament_id": 9, "created_spools": [],
                    "filament_made": False, "msg": words}, body
    assert lines == [("WARNING", "⚠️ Wizard: " + words)], lines


def test_a_new_filaments_lost_spool_names_the_filament_so_it_isnt_made_twice(client, monkeypatch):
    """RED on ae9e6595: "Filament #12 is saved, but no spool was created: Spoolman didn't
    answer in time. …", a spool that may well be there."""
    monkeypatch.setattr(spoolman_api, "create_filament", lambda data: {"id": 12})
    monkeypatch.setattr(spoolman_api, "create_spool", _spools({}))     # a yes with no record
    body = _wizard(client, filament_data={"material": "PLA", "name": "X"}, spool_data={"location": ""})
    assert body["may_have_saved"] is True and body["filament_made"] is True, body
    assert body["msg"] == ("Filament #12 is saved, but FCC couldn't tell whether the new spool was created: "
                           "Spoolman answered, but with no spool in its answer. Search for #12's spools before "
                           "adding more, and choose #12 under Existing Filament to add them, so nothing is made "
                           "twice."), body


def test_spools_made_lost_and_refused_are_each_counted(client, monkeypatch, lines):
    """RED on ae9e6595: "Only 1 of the 3 new spools were created: …", the lost one told as
    not made."""
    monkeypatch.setattr(spoolman_api, "create_spool", _spools({"id": 101}, LOST, 'HTTP 500: {"message": "<b>x</b>"}'))
    body = _wizard(client, filament_id=9, spool_data={"location": ""}, quantity=3)
    assert body["success"] is True and body["created_spools"] == [101], body
    words = ("1 of the 3 new spools was created, and FCC couldn't tell whether one more was: "
             f"{LOST_WORDS} One was not created: Spoolman refused it: <b>x</b>. Search for filament #9's "
             "spools before adding more, so none is made twice.")
    assert body["create_warning"] == words, body
    assert lines == [("WARNING", "⚠️ Wizard: " + words.replace("<b>x</b>", "&lt;b&gt;x&lt;/b&gt;"))], lines


def test_no_spool_made_one_lost_and_one_refused(client, monkeypatch):
    monkeypatch.setattr(spoolman_api, "create_spool", _spools(LOST, REFUSED))
    body = _wizard(client, filament_id=9, spool_data={"location": ""}, quantity=2)
    assert body["may_have_saved"] is True, body
    assert body["msg"] == (f"FCC couldn't tell whether 1 of the 2 new spools was created: {LOST_WORDS} The "
                           f"other one was not created: {REFUSED_WORDS}. Search for filament #9's spools "
                           "before adding more, so none is made twice."), body


@pytest.mark.parametrize("new_filament", [True, False])
def test_a_refused_create_with_no_spool_says_whether_it_made_the_filament(client, monkeypatch, new_filament):
    """RED on ae9e6595: no `filament_made`, so the page couldn't keep Create off."""
    monkeypatch.setattr(spoolman_api, "create_filament", lambda data: {"id": 12})
    monkeypatch.setattr(spoolman_api, "create_spool", _spools(REFUSED))
    which = {"filament_data": {"material": "PLA"}} if new_filament else {"filament_id": 12}
    body = _wizard(client, spool_data={"location": ""}, **which)
    assert body["filament_made"] is new_filament and "may_have_saved" not in body, body


# --- B4: the filament and manufacturer edits ---------------------------------------------------

def _filament_update(monkeypatch, raw):
    monkeypatch.setattr(spoolman_api, "get_filament", lambda fid: {"id": 5, "name": "Red"})

    def update(fid, data):
        spoolman_api.LAST_SPOOLMAN_ERROR = raw
        return None
    monkeypatch.setattr(spoolman_api, "update_filament", update)


def test_a_filament_edit_whose_answer_was_lost_says_fcc_couldnt_tell(client, monkeypatch, lines):
    """RED on ae9e6595: "Spoolman rejected update: HTTPConnectionPool(host='192.168.1.29', …"."""
    _filament_update(monkeypatch, LOST)
    body = client.post("/api/update_filament", json={"id": 5, "data": {"comment": "x"}}).get_json()
    words = f"FCC couldn't tell whether filament #5's changes saved: {LOST_WORDS} Save again to send them again."
    assert body == {"success": False, "may_have_saved": True, "msg": words}, body
    assert lines == [("WARNING", "⚠️ " + words)], lines


def test_a_filament_edit_never_sent_is_said_in_words_with_no_address(client, monkeypatch, hub):
    """RED on ae9e6595: Spoolman's address in the answer."""
    _filament_update(monkeypatch, UNREACHED)
    body = client.post("/api/update_filament", json={"id": 5, "data": {"comment": "x"}}).get_json()
    assert body == {"success": False, "msg": "Filament #5 wasn't updated: FCC couldn't reach Spoolman."}, body
    assert any("192.168.1.29" in line for _, line in hub), "hub.log keeps the raw text"


def test_a_filament_edit_spoolman_refused_keeps_its_words(client, monkeypatch):
    _filament_update(monkeypatch, "HTTP 400: bad vendor_id")
    body = client.post("/api/update_filament", json={"id": 5, "data": {"comment": "x"}}).get_json()
    assert body == {"success": False, "msg": "Spoolman rejected update: HTTP 400: bad vendor_id"}, body


def _vendor_edit(monkeypatch, raw):
    monkeypatch.setattr(spoolman_api, "get_vendor", lambda vid: {"id": 5, "name": "Old"})

    def reject(vid, data):
        raise spoolman_api.SpoolmanRejection(raw)
    monkeypatch.setattr(spoolman_api, "update_vendor_or_raise", reject)


def test_a_manufacturer_edit_whose_answer_was_lost_says_fcc_couldnt_tell(client, monkeypatch, lines):
    """RED on ae9e6595: 400, the raw text, and "edit rejected" in the Activity Log."""
    _vendor_edit(monkeypatch, LOST)
    r = client.patch("/api/vendors/5", json={"data": {"comment": "x"}})
    words = (f"FCC couldn't tell whether manufacturer #5's changes saved: {LOST_WORDS} "
             "Save again to send them again.")
    assert r.status_code == 502
    assert r.get_json() == {"success": False, "may_have_saved": True, "msg": words}
    assert lines == [("WARNING", "⚠️ " + words)], lines


def test_a_manufacturer_edit_never_sent_is_said_in_words_with_no_address(client, monkeypatch, lines, hub):
    """RED on ae9e6595: Spoolman's address in the answer and the Activity Log."""
    _vendor_edit(monkeypatch, UNREACHED)
    r = client.patch("/api/vendors/5", json={"data": {"comment": "x"}})
    words = "Manufacturer #5 wasn't saved: FCC couldn't reach Spoolman."
    assert (r.status_code, r.get_json()) == (400, {"success": False, "msg": words})
    assert lines == [("ERROR", "❌ " + words)], lines
    assert any("192.168.1.29" in line for _, line in hub), "hub.log keeps the raw text"


# --- the pages ---------------------------------------------------------------------------------

MAYBE = {"success": False, "may_have_saved": True, "filament_id": 7, "created_spools": [],
         "filament_made": False,
         "msg": ("FCC couldn't tell whether the new spool was created: Spoolman didn't answer in time. "
                 "Search for filament #7's spools before adding more, so none is made twice.")}


def _create_answered(page, answer):
    _open_new_spool(page)
    page.evaluate("(a) => { window.__answers['/api/create_inventory_wizard'] = a; window.wizardSubmit(); }", answer)
    _creates(page, 1)


def test_the_wizard_keeps_create_off_after_a_create_that_may_have_landed(wiz):  # noqa: F811
    """RED on ae9e6595: "Error: …" and Create back on, so a second press made it twice."""
    _create_answered(wiz, MAYBE)
    assert _status(wiz) == MAYBE["msg"] + LOCK_WORDS
    assert _save_off_and_locked(wiz) == [True, True]
    wiz.wait_for_timeout(3300)                       # no note of its own writes over the words
    assert _status(wiz) == MAYBE["msg"] + LOCK_WORDS
    assert wiz.evaluate("window.__errors") == []


def test_the_wizard_keeps_create_off_after_a_create_that_made_the_filament_and_no_spool(wiz):  # noqa: F811
    """RED on ae9e6595: Create back on under words saying the filament is saved."""
    answer = {"success": False, "filament_id": 12, "created_spools": [], "filament_made": True,
              "msg": ("Filament #12 is saved, but no spool was created: Spoolman refused it: x. Choose #12 "
                      "under Existing Filament to add its spools, so the filament isn't made twice.")}
    _create_answered(wiz, answer)
    assert _status(wiz) == answer["msg"] + LOCK_WORDS
    assert _save_off_and_locked(wiz) == [True, True]


def test_a_plain_refusal_leaves_create_on(wiz):  # noqa: F811
    """The control: a create that made nothing for sure can be pressed again."""
    answer = {"success": False, "filament_id": 7, "created_spools": [], "filament_made": False,
              "msg": "No spool was created: Spoolman refused it: x."}
    _create_answered(wiz, answer)
    assert _status(wiz) == "Error: " + answer["msg"]
    assert _save_off_and_locked(wiz) == [False, False]


def _error_line(page):
    return page.evaluate("() => document.getElementById('editfil-error').innerText")


def test_edit_filament_says_an_update_may_have_landed_without_calling_it_failed(ef):  # noqa: F811
    """RED on ae9e6595: "Update failed: FCC couldn't tell whether …"."""
    words = "FCC couldn't tell whether filament #7's changes saved: Spoolman didn't answer in time. Save again to send them again."
    ef.evaluate("(w) => { window.__answers['/api/update_filament'] = { success: false, may_have_saved: true, msg: w }; }",
                words)
    open_form(ef, filament(vendor=dict(BRAND), spool_weight=150.0))
    ef.locator("#editfil-name").fill("Red Two")
    save(ef)
    ef.wait_for_function("() => !document.getElementById('editfil-error').classList.contains('d-none')")
    assert _error_line(ef) == words


def test_edit_filaments_new_manufacturer_failure_says_it_once(ef):  # noqa: F811
    """B6. RED on ae9e6595: 'Couldn't create vendor "Brand Q": FCC couldn't tell whether
    manufacturer "Brand Q" was created: …'."""
    words = ('FCC couldn\'t tell whether manufacturer "Brand Q" was created: Spoolman didn\'t answer in time. '
             "Try again in a minute: if it was created, FCC finds it then instead of making a second.")
    ef.evaluate("""(w) => { window.__answers['POST /api/vendors'] = { __status: 502, __body: { success: false,
        may_have_saved: true, msg: w } }; }""", words)
    open_form(ef, filament(vendor=dict(BRAND), spool_weight=150.0))
    ef.locator("#editfil-vendor-name").fill("Brand Q")
    save(ef)
    ef.wait_for_function("() => !document.getElementById('editfil-error').classList.contains('d-none')")
    assert _error_line(ef) == words
