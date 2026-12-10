"""Group 68.11: an update keeps each Spoolman field's order, unit and default value, and so
does every field write of FCC's.

Spoolman 0.27.1's field POST replaces a field's whole definition: a property left out is
reset, so an omitted `order` becomes 0 and the field moves to the end of Spoolman's list.
setup_fields re-POSTed every field at every update, which undid Settings' "Restore Spoolman
Field Order" (found by the refresh's release check, 2026-11-16), and three of FCC's own
writers dropped the order too: a field's label refresh at FCC's start, a new choice typed in
FCC (a tag, a slicer profile) and the attribute clean-up's rebuild.

Pinned here:
  - a whole setup_fields run over a Spoolman that holds every field as asked POSTs nothing
    ("Already set up."), and every field keeps its order, unit and default value;
  - a field that needs a change (a choice from the CSV it lacks, its label) is POSTed with
    its order, unit and default value; a missing field is created; for a field list that can't
    be read nothing is sent, and the run counts a problem for it (Group 68's review, B5: it
    sent the fields as before, every setting reset);
  - no update deletes a field: the three fields FCC retired in March 2026 are left alone,
    and named when they are there;
  - a field that is there and that Spoolman wouldn't update is said as such, with what it
    keeps (its label, its type, the choices it lacks), and the run's last lines say only this
    list names it; a field that isn't there is "isn't set up", and one whose POST got no answer
    "may not be" (Group 68's review, X2: every refusal read "isn't set up", and pointed at FCC's
    next start, which checks only that a field is there);
  - every request setup_fields sends has a timeout;
  - `spoolman_api.field_post_payload`, and the three writers through it (and
    routes_config_attrs._recreate_field_payload, which keeps its answer), a choice field's
    default keeping only the choices that stay (Group 68's review, B1: Spoolman refuses a
    default naming a choice the POST doesn't send, after the rebuild's DELETE).

The run is a copy of setup_fields.py in a temp folder, so the choice CSVs on this PC (three
folders above the repo's copy) are never read: the test places its own. Every request goes
to a fake Spoolman; nothing leaves the test.

RED on 6229c16f (the commit before 68.11): 20 of 22 cases fail there; the two marked
"passes there by design" pass.
"""
from __future__ import annotations

import copy
import json
import os
import re
import runpy
import shutil
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import config_loader  # noqa: E402
import routes_config_attrs  # noqa: E402
import spoolman_api  # noqa: E402
from spoolman_extra_fake import _Resp  # noqa: E402
from test_setup_fields_migration_54_4 import FieldFake  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SETUP_FIELDS = REPO / "setup-and-rebuild" / "setup_fields.py"
FIELD_PATH = re.compile(r"/api/v1/field/(spool|filament|vendor)/([^/]+)$")


class SpoolmanFields(FieldFake):
    """FieldFake taught Spoolman 0.27.1's field POST: the body replaces the whole definition,
    an omitted order becomes 0 (FieldFake already moves the field to the end of the list), an
    omitted unit or default value is gone, and a POST that drops one of the field's choices is
    refused. Every request's timeout is kept in `timeouts`, every field POST in `posts`."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.posts = []
        self.timeouts = []

    def get(self, url, params=None, timeout=None, **kw):
        self.timeouts.append(("GET", str(url), timeout))
        return super().get(url, params=params, timeout=timeout, **kw)

    def delete(self, url, timeout=None, **kw):
        self.timeouts.append(("DELETE", str(url), timeout))
        return super().delete(url, timeout=timeout, **kw)

    def patch(self, url, json=None, timeout=None, **kw):  # noqa: A002
        self.timeouts.append(("PATCH", str(url), timeout))
        return super().patch(url, json=json, timeout=timeout, **kw)

    def post(self, url, json=None, timeout=None, **kw):  # noqa: A002
        self.timeouts.append(("POST", str(url), timeout))
        m = FIELD_PATH.search(self._path(url))
        if m:
            entity, key = m.groups()
            self.posts.append((entity, key, copy.deepcopy(json)))
            old = self.field(entity, key)
            if old and old.get("choices") and not set(old["choices"]) <= set((json or {}).get("choices") or []):
                return _Resp(400, {"message": "Cannot remove existing choices (test)."})
        resp = super().post(url, json=json, timeout=timeout, **kw)
        if m and resp.status_code == 200:
            self.field(*m.groups()).setdefault("order", 0)
        return resp

    def field(self, entity, key):
        return next((f for f in self.fields.get(entity, []) if f["key"] == key), None)


def _copy_script(tmp_path, lists_csv=None):
    """setup_fields.py in a folder of its own, four folders deep in tmp_path, so its CSV
    search (this folder and three above) finds only the CSV a test places."""
    folder = tmp_path / "a" / "b" / "c" / "d"
    folder.mkdir(parents=True)
    script = folder / "setup_fields.py"
    shutil.copyfile(SETUP_FIELDS, script)
    if lists_csv is not None:
        (folder / "3D Print Supplies - Lists.csv").write_text(lists_csv, encoding="utf-8")
    return script


def _run(script, fake, capsys):
    """One whole setup_fields run (not as __main__: it never exits) over `fake`; what it printed."""
    capsys.readouterr()
    with patch.object(config_loader, "get_api_urls", return_value=("http://spoolman.test", "")), \
            patch("requests.get", side_effect=fake.get), \
            patch("requests.post", side_effect=fake.post), \
            patch("requests.delete", side_effect=fake.delete), \
            patch("requests.patch", side_effect=fake.patch):
        ns = runpy.run_path(str(script), run_name="setup_fields_under_test")
    return ns, capsys.readouterr().out


def _settled(fake):
    """Every field gets a place, a unit and a default value of its own, as a person's
    Restore Field Order and Spoolman's own settings would leave them."""
    defaults = {"text": '"n/a"', "boolean": "false"}
    n = 0
    for entity in ("spool", "filament", "vendor"):
        for f in fake.fields.get(entity, []):
            n += 1
            f["order"] = n
            f["unit"] = f"u{n}"
            if f.get("field_type") in defaults:
                f["default_value"] = defaults[f["field_type"]]
    return copy.deepcopy(fake.fields)


@pytest.fixture
def settled(tmp_path, capsys):
    """A Spoolman set up by one run, then given its own orders, units and defaults."""
    script = _copy_script(tmp_path)
    fake = SpoolmanFields()
    ns, _out = _run(script, fake, capsys)
    assert ns["PROBLEMS"] == []
    before = _settled(fake)
    fake.posts.clear()
    fake.timeouts.clear()
    fake.events.clear()
    return script, fake, before


# --------------------------------------------------------------------------- #
# A whole setup_fields run                                                     #
# --------------------------------------------------------------------------- #

def test_a_run_over_fields_already_set_up_posts_nothing_and_keeps_every_setting(settled, capsys):
    script, fake, before = settled
    ns, out = _run(script, fake, capsys)
    assert ns["PROBLEMS"] == []
    assert fake.posts == []
    assert fake.fields == before
    count = sum(len(fs) for fs in before.values())
    assert out.count("✅ Already set up.") == count
    assert "Created/Updated" not in out
    assert out.rstrip().endswith("🎉 All Fields Configured Successfully!")


def test_a_field_with_a_new_label_keeps_its_order_unit_and_default(settled, capsys):
    script, fake, before = settled
    fake.field("filament", "nozzle_temp_max")["name"] = "Nozzle Max (old label)"
    _ns, out = _run(script, fake, capsys)
    assert [(e, k) for e, k, _b in fake.posts] == [("filament", "nozzle_temp_max")]
    was = next(f for f in before["filament"] if f["key"] == "nozzle_temp_max")
    now = fake.field("filament", "nozzle_temp_max")
    assert now["name"] == "Nozzle Temp Max"
    assert (now["order"], now["unit"], now["default_value"]) == (was["order"], was["unit"], was["default_value"])
    assert "✅ Updated." in out


def test_a_choice_from_the_csv_is_added_and_the_field_keeps_its_settings(tmp_path, capsys):
    script = _copy_script(tmp_path, lists_csv="Filament Attributes,TPU Shore\nSilk,95A\n")
    fake = SpoolmanFields()
    _run(script, fake, capsys)
    _settled(fake)
    fake.field("filament", "filament_attributes")["choices"].remove("Silk")
    fake.posts.clear()
    _ns, out = _run(script, fake, capsys)
    assert [(e, k) for e, k, _b in fake.posts] == [("filament", "filament_attributes")]
    body = fake.posts[0][2]
    assert "Silk" in body["choices"] and body["multi_choice"] is True
    now = fake.field("filament", "filament_attributes")
    assert "Silk" in now["choices"]
    assert now["order"] == body["order"] != 0 and now["unit"] == body["unit"]
    assert "Merging to protect data." in out


def test_a_missing_field_is_created(settled, capsys):
    script, fake, _before = settled
    fake.fields["vendor"] = []
    _ns, out = _run(script, fake, capsys)
    assert [(e, k) for e, k, _b in fake.posts] == [("vendor", "website")]
    assert fake.posts[0][2] == {"name": "Vendor Website", "field_type": "text"}
    assert fake.field("vendor", "website")["order"] == 0
    assert "✅ Created." in out


def test_a_field_list_it_cant_read_sends_nothing_and_counts_a_problem(settled, capsys):
    """Group 68's review (B5): with a field list it can't read, setup_fields can't tell whether a
    field is set up as asked, and a POST without its settings resets its place, unit and default.
    Nothing is sent for that entity, and the run counts one problem for it, so update.sh says the
    step failed and mails it. RED on ecfdb201: every field went out without its settings."""
    script, fake, before = settled
    fake.field_reads_fail = True
    ns, out = _run(script, fake, capsys)
    assert fake.posts == []
    assert fake.fields == before, "a setting was changed"
    assert "Couldn't read Spoolman's filament field list (HTTP 503), so this field wasn't checked or changed" in out
    unread = sorted(p.split()[1] for p in ns["PROBLEMS"] if p.startswith("Spoolman's "))
    assert unread == ["filament", "spool", "vendor"], ns["PROBLEMS"]
    # The container_slot migration couldn't check the type: that one is a problem, as before.
    assert sum("container_slot's type wasn't checked" in p for p in ns["PROBLEMS"]) == 1, ns["PROBLEMS"]


def test_one_field_list_it_cant_read_is_never_a_successful_run(settled, capsys):
    """Group 68's review (B5): the vendor list alone unread (its one field is a text field, so no
    POST was refused to count) ended "All Fields Configured Successfully!" with the field's
    settings reset. RED on ecfdb201."""
    script, fake, before = settled
    real_get = fake.get

    def get(url, **kw):
        if str(url).endswith("/api/v1/field/vendor"):
            return _Resp(503, {"message": "unavailable (test)"})
        return real_get(url, **kw)

    fake.get = get
    ns, out = _run(script, fake, capsys)
    assert fake.posts == []
    assert ns["PROBLEMS"] and all("vendor field list couldn't be read" in p for p in ns["PROBLEMS"]), ns["PROBLEMS"]
    assert "All Fields Configured Successfully" not in out


def test_a_field_list_that_answers_later_in_the_run_names_only_the_fields_it_missed(settled, capsys):
    """The check of Group 68's review fixes (G3): a field list that couldn't be read isn't kept,
    so the fields after it read it again and are checked. The problem said every one of FCC's
    spool fields went unchecked when one read failed; it names the fields that did, with how many
    there are, and an entity whose every read failed says so. RED on d8f91436."""
    script, fake, before = settled
    real_get = fake.get
    calls = {"spool": 0}

    def get(url, **kw):
        if str(url).endswith("/api/v1/field/spool"):
            calls["spool"] += 1
            if calls["spool"] <= 2:
                return _Resp(503, {"message": "unavailable (test)"})
        if str(url).endswith("/api/v1/field/vendor"):
            return _Resp(503, {"message": "unavailable (test)"})
        if str(url).endswith("/api/v1/field/filament"):
            raise spoolman_api.requests.exceptions.ConnectTimeout("no answer (test)")
        return real_get(url, **kw)

    fake.get = get
    ns, out = _run(script, fake, capsys)
    assert fake.posts == []
    assert fake.fields == before, "a setting was changed"
    spool_fields = out.count("🔧 Processing spool field:")
    filament_fields = out.count("🔧 Processing filament field:")
    assert out.count("✅ Already set up.") == spool_fields - 2      # the spool fields after the two reads
    unread = [p for p in ns["PROBLEMS"] if p.startswith("Spoolman's ")]
    assert unread == [
        f"Spoolman's spool field list couldn't be read (HTTP 503) for 2 of FCC's {spool_fields} spool fields, so "
        f"“Physical Source” and “Physical Source Slot” weren't checked or set up: run the update again once "
        f"Spoolman answers",
        f"Spoolman's filament field list couldn't be read (no answer: no answer (test)), so none of FCC's "
        f"{filament_fields} filament fields was checked or set up: run the update again once Spoolman answers",
        "Spoolman's vendor field list couldn't be read (HTTP 503), so FCC's vendor field “Vendor Website” wasn't "
        "checked or set up: run the update again once Spoolman answers",
    ], ns["PROBLEMS"]


def test_a_field_its_rebuild_couldnt_make_again_that_a_later_create_makes_is_no_problem(settled, capsys):
    """The check of Group 68's review fixes (G4): container_slot's type migration deletes the
    field and makes it again as text. When that POST is refused, the plain create later in the run
    makes it, but the run still listed "isn't set up" (and its last lines said every save that uses
    such a field fails), and the field came back at the end of Spoolman's list with no unit. Now the
    later create's success takes that problem back, and the field keeps the place and unit it had
    before its rebuild. The values the rebuild's delete wiped are still listed, to put back by
    hand. RED on d8f91436."""
    script, fake, _before = settled
    slot = fake.field("spool", "container_slot")
    slot["field_type"] = "integer"
    slot.pop("default_value", None)
    place = (slot["order"], slot["unit"])
    fake.add("spool", 1, location="SHELF-1", extra={"container_slot": "2"})
    real_post = fake.post
    refused = []

    def post(url, json=None, **kw):  # noqa: A002
        if str(url).endswith("/api/v1/field/spool/container_slot") and not refused:
            refused.append(copy.deepcopy(json))
            fake.posts.append(("spool", "container_slot", copy.deepcopy(json)))
            return _Resp(500, {"message": "database is locked (test)"})
        return real_post(url, json=json, **kw)

    fake.post = post
    ns, out = _run(script, fake, capsys)
    assert refused, "the rebuild's POST went out"
    now = fake.field("spool", "container_slot")
    assert now is not None and now["field_type"] == "text", now
    assert (now.get("order"), now.get("unit")) == place, now
    assert not [p for p in ns["PROBLEMS"] if "container_slot (\u201cContainer / MMU Slot\u201d)" in p], ns["PROBLEMS"]
    assert [p for p in ns["PROBLEMS"] if p.startswith("container_slot's rebuild failed")], ns["PROBLEMS"]
    assert "Every save that uses a field that isn't set up fails" not in out
    assert "set up after all" in out, out


def test_a_rebuild_whose_answer_was_lost_is_no_problem_once_a_later_create_finds_it_set_up(settled, capsys):
    """The end check of Group 68 (A1): G4's take-back ran only after a later create's own POST
    landed. When the rebuild's POST lands but its answer is lost, the run says the field "may
    not be set up"; the plain create later finds it set up as asked and stops at "Already set
    up.", and the problem stayed, with "Every save that uses a field that isn't set up fails"
    at the run's end and in update.sh's mail."""
    script, fake, _before = settled
    slot = fake.field("spool", "container_slot")
    slot["field_type"] = "integer"
    slot.pop("default_value", None)
    fake.add("spool", 1, location="SHELF-1", extra={"container_slot": "2"})
    real_post = fake.post
    lost = []

    def post(url, json=None, **kw):  # noqa: A002
        if str(url).endswith("/api/v1/field/spool/container_slot") and not lost:
            lost.append(copy.deepcopy(json))
            real_post(url, json=json, **kw)          # Spoolman takes it, and its answer is lost
            raise requests.exceptions.ReadTimeout("Read timed out. (read timeout=15)")
        return real_post(url, json=json, **kw)

    fake.post = post
    ns, out = _run(script, fake, capsys)
    assert lost, "the rebuild's POST went out"
    now = fake.field("spool", "container_slot")
    assert now is not None and now["field_type"] == "text", now
    assert not [p for p in ns["PROBLEMS"] if "container_slot (\u201cContainer / MMU Slot\u201d)" in p], ns["PROBLEMS"]
    assert "container_slot" not in ns["_NOT_SET_UP"], ns["_NOT_SET_UP"]
    assert "Every save that uses a field that isn't set up fails" not in out
    assert "set up after all" in out, out


@pytest.mark.parametrize("rebuild", ["refused", "lost, nothing landed"])
def test_a_last_create_whose_answer_was_lost_but_landed_is_no_problem(settled, capsys, rebuild):
    """The check of the end check's fixes (M2): A1's take-back ran only when a later create of
    the field found it set up. The container_slot migration's rebuild failed (refused, or its
    answer lost with nothing landed), the plain create after it landed with its answer lost,
    and no create came after that one: the run ended saying the field isn't set up, and
    "Every save that uses a field that isn't set up fails", over a field Spoolman had as asked.
    The run's end reads such a field again."""
    script, fake, _before = settled
    slot = fake.field("spool", "container_slot")
    slot["field_type"] = "integer"
    slot.pop("default_value", None)
    fake.add("spool", 1, location="SHELF-1", extra={"container_slot": "2"})
    real_post = fake.post
    posts = []

    def post(url, json=None, **kw):  # noqa: A002
        if str(url).endswith("/api/v1/field/spool/container_slot"):
            posts.append(copy.deepcopy(json))
            if len(posts) == 1 and rebuild == "refused":
                fake.posts.append(("spool", "container_slot", copy.deepcopy(json)))
                return _Resp(500, {"message": "database is locked (test)"})
            if len(posts) > 1:
                real_post(url, json=json, **kw)      # the plain create lands, and its answer is lost
            raise requests.exceptions.ReadTimeout("Read timed out. (read timeout=15)")
        return real_post(url, json=json, **kw)

    fake.post = post
    ns, out = _run(script, fake, capsys)
    assert len(posts) == 2, "the rebuild's POST, then the plain create's"
    now = fake.field("spool", "container_slot")
    assert now is not None and now["field_type"] == "text" and now["name"] == "Container / MMU Slot", now
    assert not [p for p in ns["PROBLEMS"] if "container_slot (\u201cContainer / MMU Slot\u201d)" in p], ns["PROBLEMS"]
    assert "container_slot" not in ns["_NOT_SET_UP"], ns["_NOT_SET_UP"]
    assert "Every save that uses a field that isn't set up fails" not in out
    assert "set up after all" in out, out


def test_a_field_still_missing_at_the_runs_end_stays_a_problem(settled, capsys):
    """M2's guard: the end's read takes back only a field Spoolman has as the run asked, so a
    rebuild and a plain create that were both refused still end the run saying so."""
    script, fake, _before = settled
    slot = fake.field("spool", "container_slot")
    slot["field_type"] = "integer"
    slot.pop("default_value", None)
    fake.add("spool", 1, location="SHELF-1", extra={"container_slot": "2"})
    real_post = fake.post

    def post(url, json=None, **kw):  # noqa: A002
        if str(url).endswith("/api/v1/field/spool/container_slot"):
            fake.posts.append(("spool", "container_slot", copy.deepcopy(json)))
            return _Resp(500, {"message": "database is locked (test)"})
        return real_post(url, json=json, **kw)

    fake.post = post
    ns, out = _run(script, fake, capsys)
    assert fake.field("spool", "container_slot") is None
    assert "container_slot" in ns["_NOT_SET_UP"], ns["_NOT_SET_UP"]
    assert "Every save that uses a field that isn't set up fails" in out


def _refusing(fake, refuse, answer=None, error=None):
    """fake's POST, with the field POSTs `refuse` names ((entity, key) pairs) refused with
    `answer` (a _Resp) or raising `error`, as a Spoolman that won't take them; the rest go on."""
    real_post = fake.post

    def post(url, json=None, **kw):  # noqa: A002
        m = FIELD_PATH.search(fake._path(url))
        if m and m.groups() in refuse:
            fake.posts.append((*m.groups(), copy.deepcopy(json)))
            if error is not None:
                raise error
            return answer
        return real_post(url, json=json, **kw)

    fake.post = post


def test_a_choice_spoolman_wont_add_says_the_field_couldnt_be_updated_and_what_it_lacks(tmp_path, capsys):
    """The field is there: only its update was refused. It keeps its old list, so a save that
    uses the new choice fails, and only this run's list says so: FCC's start checks that a
    field is there, never its choices. RED on a71a3371: "isn't set up", and "FCC's next start
    says in its Activity Log which of its fields aren't set up"."""
    script = _copy_script(tmp_path, lists_csv="Filament Attributes,TPU Shore\nSilk,95A\n")
    fake = SpoolmanFields()
    _run(script, fake, capsys)
    _settled(fake)
    fake.field("filament", "filament_attributes")["choices"].remove("Silk")
    fake.posts.clear()
    _refusing(fake, {("filament", "filament_attributes")}, _Resp(500, {"message": "database is locked"}))
    ns, out = _run(script, fake, capsys)
    assert [(e, k) for e, k, _b in fake.posts] == [("filament", "filament_attributes")]
    assert ns["PROBLEMS"] == [
        'filament field filament_attributes (“Filament Attributes”) couldn\'t be updated: Spoolman answered '
        'HTTP 500: {"message": "database is locked"}. Spoolman keeps it as it was: its choices lack “Silk”, so '
        'a save that uses a choice it lacks fails'], ns["PROBLEMS"]
    assert "isn't set up" not in out
    assert ("   A field that couldn't be updated keeps what Spoolman had: FCC's start checks that each of its "
            "fields is there, never its type or its choices, so a new choice or type it refused is named only "
            "here.") in out
    assert "FCC's next start says in its Activity Log" not in out


def test_a_label_spoolman_wont_take_says_saves_still_work(settled, capsys):
    script, fake, _before = settled
    fake.field("filament", "nozzle_temp_max")["name"] = "Nozzle Max (old label)"
    _refusing(fake, {("filament", "nozzle_temp_max")}, _Resp(400, {"message": "name too long (test)"}))
    ns, _out = _run(script, fake, capsys)
    assert ns["PROBLEMS"] == [
        'filament field nozzle_temp_max (“Nozzle Temp Max”) couldn\'t be updated: Spoolman answered HTTP 400: '
        '{"message": "name too long (test)"}. Spoolman keeps it as it was: its label stays “Nozzle Max (old '
        'label)”. Saves still work: only Spoolman\'s own label is out of date'], ns["PROBLEMS"]
    assert fake.field("filament", "nozzle_temp_max")["name"] == "Nozzle Max (old label)"


def test_a_type_spoolman_wont_change_names_the_type_it_keeps(settled, capsys):
    script, fake, _before = settled
    fake.field("spool", "spool_temp")["field_type"] = "integer"
    _refusing(fake, {("spool", "spool_temp")}, _Resp(400, {"message": "Field type cannot be changed (test)"}))
    ns, _out = _run(script, fake, capsys)
    assert ns["PROBLEMS"] == [
        'spool field spool_temp (“Temp Resistance”) couldn\'t be updated: Spoolman answered HTTP 400: '
        '{"message": "Field type cannot be changed (test)"}. Spoolman keeps it as it was: its type stays '
        'integer, so a save FCC makes of it may fail'], ns["PROBLEMS"]


def test_a_missing_field_spoolman_refuses_isnt_set_up_and_fccs_start_names_it(settled, capsys):
    """Passes on a71a3371 by design (its words are the ones before): the field isn't there, so
    every save that carries it fails, and FCC's next start names it."""
    script, fake, _before = settled
    fake.fields["vendor"] = []
    _refusing(fake, {("vendor", "website")}, _Resp(500, {"message": "database is locked"}))
    ns, out = _run(script, fake, capsys)
    assert ns["PROBLEMS"] == [
        'vendor field website (“Vendor Website”) isn\'t set up: Spoolman answered HTTP 500: '
        '{"message": "database is locked"}'], ns["PROBLEMS"]
    assert ("   Every save that uses a field that isn't set up fails. FCC's next start says in its Activity Log"
            " which of its fields aren't set up in Spoolman.") in out
    assert "named only here" not in out


def test_a_post_that_got_no_answer_says_the_field_may_not_be_set_up_or_updated(settled, capsys):
    """A POST with no answer may have landed. RED on a71a3371: "isn't set up: Spoolman didn't
    answer", of a field that was there and of one that may now be."""
    import requests as real_requests

    script, fake, _before = settled
    fake.fields["vendor"] = []
    fake.field("filament", "nozzle_temp_max")["name"] = "Nozzle Max (old label)"
    _refusing(fake, {("vendor", "website"), ("filament", "nozzle_temp_max")},
              error=real_requests.ReadTimeout("Read timed out. (read timeout=15)"))
    ns, out = _run(script, fake, capsys)
    assert sorted(ns["PROBLEMS"]) == [
        "filament field nozzle_temp_max (“Nozzle Temp Max”) may not have been updated: Spoolman didn't answer "
        "(Read timed out. (read timeout=15)). If it wasn't, Spoolman keeps it as it was: its label stays “Nozzle "
        "Max (old label)”. Saves still work: only Spoolman's own label is out of date",
        "vendor field website (“Vendor Website”) may not be set up: Spoolman didn't answer (Read timed out. (read "
        "timeout=15))",
    ], ns["PROBLEMS"]
    assert "Every save that uses a field that isn't set up fails." in out
    assert "named only here" in out


def test_no_run_deletes_a_field_and_a_retired_one_is_named(settled, capsys):
    script, fake, _before = settled
    fake.fields["spool"].append({"key": "label_printed", "name": "Label Printed", "field_type": "boolean",
                                 "order": 0})
    fake.add("spool", 7, extra={"label_printed": "true"})
    _ns, out = _run(script, fake, capsys)
    assert fake.deleted() == []
    assert fake.field("spool", "label_printed") is not None
    assert fake.records["spool"][7]["extra"]["label_printed"] == "true"
    assert ("ℹ️ Spoolman has a spool field named label_printed, which FCC retired in March 2026. FCC no "
            "longer deletes it at an update") in out


def test_every_request_setup_fields_sends_has_a_timeout(settled, capsys):
    script, fake, _before = settled
    fake.field("filament", "nozzle_temp_max")["name"] = "Old label"
    fake.fields["vendor"] = []
    _run(script, fake, capsys)
    assert fake.timeouts, "the run sent nothing"
    assert [t for t in fake.timeouts if not t[2]] == []
    assert {t[0] for t in fake.timeouts} >= {"GET", "POST"}


def test_a_first_run_over_an_empty_spoolman_sets_everything_up(tmp_path, capsys):
    """Passes there by design: the first run of a new install, as before."""
    script = _copy_script(tmp_path)
    fake = SpoolmanFields()
    ns, out = _run(script, fake, capsys)
    assert ns["PROBLEMS"] == []
    assert fake.field("spool", "container_slot")["field_type"] == "text"
    assert fake.field("vendor", "website") is not None
    assert out.rstrip().endswith("🎉 All Fields Configured Successfully!")


def test_the_container_slot_rebuild_keeps_the_fields_place(tmp_path, capsys):
    """The migration's rebuild (an integer container_slot to text) deletes the field and makes
    it again: it keeps its order and unit, but not an integer's default value, which a text
    field can't take."""
    script = _copy_script(tmp_path)
    fake = SpoolmanFields()
    _run(script, fake, capsys)
    _settled(fake)
    slot = fake.field("spool", "container_slot")
    slot.update({"field_type": "integer", "order": 9, "unit": "slot", "default_value": "2"})
    fake.add("spool", 5, extra={"container_slot": "3"}, location="BOX-1")
    ns, out = _run(script, fake, capsys)
    assert ns["PROBLEMS"] == []
    now = fake.field("spool", "container_slot")
    assert (now["field_type"], now["order"], now["unit"]) == ("text", 9, "slot")
    assert "default_value" not in now
    assert fake.records["spool"][5]["extra"]["container_slot"] == '"3"'


# --------------------------------------------------------------------------- #
# FCC's own field writers                                                      #
# --------------------------------------------------------------------------- #

SETTLED = {"order": 4, "unit": "°C", "default_value": '"210"'}


def test_the_payload_echoes_every_setting_spoolman_gave():
    existing = {"key": "nozzle_temp_max", "entity_type": "filament", "name": "Old", "field_type": "text", **SETTLED}
    assert spoolman_api.field_post_payload(existing, name="Nozzle Temp Max") == {
        "name": "Nozzle Temp Max", "field_type": "text", **SETTLED}


def test_the_payload_leaves_out_a_setting_spoolman_left_out():
    existing = {"key": "k", "name": "N", "field_type": "text", "order": 0, "unit": None}
    assert spoolman_api.field_post_payload(existing) == {"name": "N", "field_type": "text", "order": 0}


@pytest.mark.parametrize("multi, sent", [(True, True), (False, False), (None, True)])
def test_a_choice_field_keeps_its_choices_and_multi_choice(multi, sent):
    existing = {"key": "k", "name": "N", "field_type": "choice", "choices": ["A"], "multi_choice": multi,
                "order": 2}
    out = spoolman_api.field_post_payload(existing, choices=["A", "B"])
    assert out == {"name": "N", "field_type": "choice", "choices": ["A", "B"], "multi_choice": sent, "order": 2}


def test_another_type_sends_no_choices_or_multi_choice():
    existing = {"key": "k", "name": "N", "field_type": "text", "multi_choice": None, "choices": None}
    assert spoolman_api.field_post_payload(existing) == {"name": "N", "field_type": "text"}


def test_a_type_change_drops_the_old_types_default_value():
    existing = {"key": "k", "name": "N", "field_type": "integer", "default_value": "2", "order": 3}
    assert spoolman_api.field_post_payload(existing, field_type="text") == {
        "name": "N", "field_type": "text", "order": 3}


def test_no_definition_sends_the_change_alone():
    assert spoolman_api.field_post_payload(None, name="N", field_type="text") == {"name": "N", "field_type": "text"}


def _spoolman_would_refuse(body):
    """Spoolman 0.27.1's check of a field POST's default value (extra_field_registry's
    validate_extra_field, before anything is stored): a choice field's default must be a value of
    the field, each of its choices one of the POST's choices ("Default value is not valid: Value
    list contains invalid choices.", HTTP 400). None when it would take the body."""
    if body.get("field_type") != "choice" or body.get("default_value") is None:
        return None
    value = json.loads(body["default_value"])
    values = value if isinstance(value, list) else [value]
    if any(v not in (body.get("choices") or []) for v in values):
        return "Default value is not valid: Value list contains invalid choices."
    return None


@pytest.mark.parametrize("multi, default, choices, sent", [
    (True, '["A", "B"]', ["A"], '["A"]'),         # the choice that goes leaves the default
    (True, '["B"]', ["A"], None),                 # nothing of it stays: no default
    (False, '"B"', ["A"], None),                  # a single choice that goes
    (True, '["A"]', ["A"], '["A"]'),              # a default that stays is sent as Spoolman gave it
    (False, '"A"', ["A", "C"], '"A"'),
])
def test_a_choice_default_keeps_only_the_choices_that_stay(multi, default, choices, sent):
    """Group 68's review (B1): Spoolman refuses a POST whose default names a choice the POST
    doesn't send, and a rebuild's POST comes after the field's DELETE. RED on ecfdb201 for the
    first three: the old default went out."""
    existing = {"key": "k", "name": "N", "field_type": "choice", "choices": ["A", "B"], "multi_choice": multi,
                "default_value": default, "order": 2}
    out = spoolman_api.field_post_payload(existing, choices=choices)
    assert out.get("default_value") == sent, out
    assert _spoolman_would_refuse(out) is None


def test_a_default_fcc_cant_read_is_sent_as_it_was():
    existing = {"key": "k", "name": "N", "field_type": "choice", "choices": ["A"], "multi_choice": True,
                "default_value": "not json"}
    assert spoolman_api.field_post_payload(existing, choices=["A"])["default_value"] == "not json"


def test_the_payload_never_changes_the_definition_it_was_given():
    existing = {"key": "k", "name": "N", "field_type": "choice", "choices": ["A"], "multi_choice": True}
    out = spoolman_api.field_post_payload(existing, choices=["A", "B"])
    out["choices"].append("C")
    assert existing["choices"] == ["A"]


@pytest.fixture
def sm(monkeypatch):
    """spoolman_api's requests answered by a stand-in; every POST body kept."""
    calls = {"posts": [], "fields": {}}

    def get(url, **kw):
        m = re.search(r"/api/v1/field/(spool|filament|vendor)$", url)
        if m:
            return _Resp(200, copy.deepcopy(calls["fields"].get(m.group(1), [])))
        if url.endswith("/api/v1/filament"):
            return _Resp(200, copy.deepcopy(calls.get("filaments", [])))
        return _Resp(404, {"message": "no such route (test)"})

    def post(url, json=None, **kw):  # noqa: A002
        calls["posts"].append((url, copy.deepcopy(json)))
        return _Resp(200, [])

    monkeypatch.setattr(spoolman_api.requests, "get", get)
    monkeypatch.setattr(spoolman_api.requests, "post", post)
    monkeypatch.setattr(spoolman_api.requests, "delete", lambda url, **kw: _Resp(200, []))
    monkeypatch.setattr(spoolman_api.requests, "patch", lambda url, **kw: _Resp(200, {}))
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: ("http://sm.test", ""))
    for level in ("info", "warning", "error"):
        monkeypatch.setattr(spoolman_api.state.logger, level, lambda *a, **k: None)
    monkeypatch.setattr(spoolman_api.state, "add_log_entry", lambda *a, **k: None)
    return calls


def test_a_label_refresh_at_fccs_start_keeps_the_fields_settings(sm):
    sm["fields"]["filament"] = [{"key": "nozzle_temp_max", "entity_type": "filament",
                                 "name": "Nozzle Max (old)", "field_type": "text", **SETTLED}]
    assert spoolman_api.ensure_extra_field("filament", "nozzle_temp_max", "Nozzle Temp Max", "text") is True
    assert sm["posts"] == [("http://sm.test/api/v1/field/filament/nozzle_temp_max",
                            {"name": "Nozzle Temp Max", "field_type": "text", **SETTLED})]


def test_a_new_choice_typed_in_fcc_keeps_the_fields_settings(sm):
    sm["fields"]["filament"] = [{"key": "slicer_profile", "entity_type": "filament", "name": "Slicer Profile",
                                 "field_type": "choice", "multi_choice": False, "choices": ["A"],
                                 "order": 6, "default_value": '"A"'}]
    assert spoolman_api.update_extra_field_choices("filament", "slicer_profile", ["B"])["success"] is True
    assert sm["posts"] == [("http://sm.test/api/v1/field/filament/slicer_profile",
                            {"name": "Slicer Profile", "field_type": "choice", "multi_choice": False,
                             "choices": ["A", "B"], "order": 6, "default_value": '"A"'})]


def test_the_attribute_clean_up_rebuild_keeps_the_fields_settings(sm):
    sm["fields"]["filament"] = [{"key": "filament_attributes", "entity_type": "filament",
                                 "name": "Filament Attributes", "field_type": "choice", "multi_choice": True,
                                 "choices": ["Basic", "Wood"], "order": 3, "unit": "tags"}]
    sm["filaments"] = [{"id": 1, "name": "PLA", "extra": {"filament_attributes": '["Basic"]'}}]
    spoolman_api.ensure_filament_attributes_cleaned()
    rebuilt = [body for url, body in sm["posts"] if url.endswith("/field/filament/filament_attributes")]
    assert rebuilt == [{"name": "Filament Attributes", "field_type": "choice", "multi_choice": True,
                        "choices": ["Basic"], "order": 3, "unit": "tags"}]


def test_the_clean_up_rebuild_keeps_only_the_default_choices_that_stay(sm):
    """Group 68's review (B1): a default naming a choice the clean-up removes ("Wood") was sent
    with the rebuilt field, Spoolman refused that POST after the DELETE had landed, and the field
    was left missing with every filament's tags gone. RED on ecfdb201."""
    sm["fields"]["filament"] = [{"key": "filament_attributes", "entity_type": "filament",
                                 "name": "Filament Attributes", "field_type": "choice", "multi_choice": True,
                                 "choices": ["Basic", "Silk", "Wood"], "order": 3,
                                 "default_value": '["Basic", "Wood"]'}]
    sm["filaments"] = [{"id": 1, "name": "PLA", "extra": {"filament_attributes": '["Basic"]'}}]
    spoolman_api.ensure_filament_attributes_cleaned()
    rebuilt = [body for url, body in sm["posts"] if url.endswith("/field/filament/filament_attributes")]
    assert rebuilt == [{"name": "Filament Attributes", "field_type": "choice", "multi_choice": True,
                        "choices": ["Basic", "Silk"], "order": 3, "default_value": '["Basic"]'}], rebuilt
    assert _spoolman_would_refuse(rebuilt[0]) is None


def test_a_purge_keeps_only_the_default_choices_that_stay():
    """Group 68's review (B1), for the attribute manager's PURGE and Sweep (the same rule). RED on
    ecfdb201 (and before 68.11: the old payload echoed the default too)."""
    field = {"key": "filament_attributes", "name": "Filament Attributes", "field_type": "choice",
             "multi_choice": True, "choices": ["A", "B"], "order": 5, "default_value": '["B"]'}
    body = routes_config_attrs._recreate_field_payload(field, ["A"])
    assert "default_value" not in body, body
    assert _spoolman_would_refuse(body) is None


def test_the_attribute_managers_rebuild_payload_is_the_one_rule():
    """Passes there by design: its answer is the same as before, now from field_post_payload."""
    field = {"key": "filament_attributes", "name": "Filament Attributes", "field_type": "choice",
             "multi_choice": None, "choices": ["A", "B"], "order": 5, "unit": None, "default_value": '["A"]'}
    assert routes_config_attrs._recreate_field_payload(field, ["A"]) == {
        "name": "Filament Attributes", "field_type": "choice", "multi_choice": True, "choices": ["A"],
        "order": 5, "default_value": '["A"]'}
