"""The review of Group 68 (Y3, Y4, Y5): what the integration suite does to dev's records.

Offline, on tests/spoolman_extra_fake.SpoolmanHTTPFake (requests.get / delete / post stand-ins
inside each test; no test here sends a request). The three integration modules run only with
RUN_INTEGRATION=1, so their helpers are pinned here:

- Y3: the vendor-merge probe's teardown deleted again, by id, the vendor its own DELETE had
  deleted. Dev's Spoolman gives a deleted highest id to the next record made, so that second
  delete could take another run's vendor, or a person's, and Spoolman clears the manufacturer
  of every filament on it.
- Y4: the integration suite's _ensure_extra_field POSTed {name, field_type} for dev's real
  fields. Spoolman 0.27 replaces a field's whole definition at a POST, so that relabelled them
  with test labels ("Spool Temp" for FCC's "Temp Resistance") and reset their order, unit and
  default.
- Y5: the attributes module's scratch filament had no throwaway prefix, so the test-record
  sweep never found one a killed run left.
"""
from __future__ import annotations

import datetime

import pytest
import requests

import conftest
import test_filament_attributes_bulk_api as attrs_module
import test_spoolman_integration as integration
import test_vendor_merge_real_66_9 as merge_probe
from spoolman_extra_fake import SpoolmanHTTPFake

URL = "http://spoolman.test:7913"


def _field(key, name, field_type="text", **more):
    return {"key": key, "name": name, "field_type": field_type, "entity_type": "spool", **more}


@pytest.fixture
def fake(monkeypatch):
    sm = SpoolmanHTTPFake(fields={
        "spool": [_field("spool_temp", "Temp Resistance", order=7, unit="°C", default_value="60")],
        "filament": [],
    })
    sm.posts = []

    def post(url, json=None, timeout=None, **kw):
        sm.posts.append((str(url).replace(URL, ""), json))
        entity, key = str(url).rstrip("/").split("/")[-2:]
        sm.fields[entity] = [f for f in sm.fields.get(entity, []) if f["key"] != key]
        sm.fields[entity].append({"key": key, **(json or {})})

        class _Ok:
            ok, status_code, text = True, 200, ""
        return _Ok()

    monkeypatch.setattr(requests, "get", sm.get)
    monkeypatch.setattr(requests, "delete", sm.delete)
    monkeypatch.setattr(requests, "post", post)
    return sm


# ---------------------------------------------------------------------------
# Y3: the vendor-merge probe deletes only the record it made
# ---------------------------------------------------------------------------

def test_the_probe_never_deletes_a_record_made_since_under_its_number(fake, monkeypatch):
    monkeypatch.setitem(merge_probe._NAMES, ("vendor", 7), "__fcc_test_g66_9_probe_ab12")
    fake.add("vendor", 7, name="Another run's vendor")       # the number, given again
    fake.add("filament", 70, name="Galaxy Black", vendor={"id": 7, "name": "Another run's vendor"})

    merge_probe._delete(URL, "vendor", 7)

    assert fake.delete_log == []
    assert fake.records["filament"][70]["vendor"]["id"] == 7


def test_the_probe_deletes_its_own_record_and_passes_over_one_gone(fake, monkeypatch):
    monkeypatch.setitem(merge_probe._NAMES, ("vendor", 7), "__fcc_test_g66_9_probe_ab12")
    monkeypatch.setitem(merge_probe._NAMES, ("vendor", 8), "__fcc_test_g66_9_probe_cd34")
    fake.add("vendor", 7, name="__fcc_test_g66_9_probe_ab12")

    merge_probe._delete(URL, "vendor", 7)
    merge_probe._delete(URL, "vendor", 8)                    # Spoolman's 404: nothing to send

    assert fake.delete_log == ["/api/v1/vendor/7"]


def test_the_probe_leaves_its_vendor_while_a_filament_is_on_it(fake, monkeypatch):
    # The review of Group 68's check, L1: Spoolman clears the manufacturer of
    # every filament on a vendor it deletes.
    monkeypatch.setitem(merge_probe._NAMES, ("vendor", 7), "__fcc_test_g66_9_probe_ab12")
    fake.add("vendor", 7, name="__fcc_test_g66_9_probe_ab12")
    fake.add("filament", 70, name="Silk Gold", vendor={"id": 7, "name": "__fcc_test_g66_9_probe_ab12"})

    with pytest.warns(pytest.PytestWarning, match=r"Left the throwaway vendor #7 .*filament #70"):
        merge_probe._delete(URL, "vendor", 7)

    assert fake.delete_log == []
    assert fake.records["filament"][70]["vendor"]["id"] == 7


class _Busy:
    """A 503 as requests answers one: raise_for_status raises HTTPError."""
    status_code, ok, text = 503, False, '{"message": "busy"}'

    def json(self):
        return {"message": "busy"}

    def raise_for_status(self):
        raise requests.HTTPError("503 Server Error: Service Unavailable")


def test_the_probe_sends_nothing_for_a_record_it_cant_read(fake, monkeypatch):
    monkeypatch.setitem(merge_probe._NAMES, ("vendor", 7), "__fcc_test_g66_9_probe_ab12")
    fake.add("vendor", 7, name="__fcc_test_g66_9_probe_ab12")
    fake.script("GET", "/api/v1/vendor/7", _Busy())

    merge_probe._delete(URL, "vendor", 7)

    assert fake.delete_log == []


# ---------------------------------------------------------------------------
# Y4: the integration suite's field helper leaves a field that is there alone
# ---------------------------------------------------------------------------

def test_a_field_that_is_there_is_left_exactly_as_it_is(fake):
    integration._ensure_extra_field(URL, "spool", "spool_temp", "Spool Temp")

    assert fake.posts == []
    assert fake.fields["spool"] == [_field("spool_temp", "Temp Resistance", order=7, unit="°C",
                                           default_value="60")]


def test_a_missing_field_of_fccs_is_set_up_with_fccs_label_and_type(fake):
    integration._ensure_extra_field(URL, "spool", "prusament_length_m", "Prusament Length M")
    integration._ensure_extra_field(URL, "filament", "needs_label_print", "Needs Label Print", "boolean")

    assert fake.posts == [
        ("/api/v1/field/spool/prusament_length_m", {"name": "Length (m)", "field_type": "text"}),
        ("/api/v1/field/filament/needs_label_print", {"name": "Needs Label Print", "field_type": "boolean"}),
    ]


def test_a_missing_field_fcc_doesnt_have_takes_the_tests_label(fake):
    integration._ensure_extra_field(URL, "spool", "nozzle_temp_max", "Nozzle Temp Max")

    assert fake.posts == [("/api/v1/field/spool/nozzle_temp_max",
                           {"name": "Nozzle Temp Max", "field_type": "text"})]


def test_a_missing_choice_field_fails_the_test_and_posts_nothing(fake):
    with pytest.raises(pytest.fail.Exception, match=r"`spool_type` isn't set up .*setup_fields\.py"):
        integration._ensure_extra_field(URL, "spool", "spool_type", "Spool Type")
    assert fake.posts == []


@pytest.mark.parametrize("answer", [(503, {"message": "busy"}), (200, {"not": "a list"}),
                                    requests.exceptions.ConnectionError("down")])
def test_a_field_list_it_cant_read_fails_the_test_and_posts_nothing(fake, answer):
    fake.script("GET", "/api/v1/field/spool", answer)
    with pytest.raises(pytest.fail.Exception, match=r"Couldn't read the spool fields"):
        integration._ensure_extra_field(URL, "spool", "spool_temp", "Spool Temp")
    assert fake.posts == []


# ---------------------------------------------------------------------------
# Y5: the attributes module's scratch filament is one the sweep finds
# ---------------------------------------------------------------------------

def test_the_attribute_tests_scratch_filament_carries_the_throwaway_prefix():
    name = attrs_module.SCRATCH_FILAMENT_NAME
    assert name.startswith(conftest.TEST_RECORD_PREFIX), name
    now = datetime.datetime(2026, 12, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
    plan = conftest.plan_test_record_sweep(
        [], [{"id": 9, "name": name, "registered": "2026-12-08T09:00:00Z"}], [], now)
    assert [e["id"] for e in plan["filament"]] == [9]
