"""Group 68.8: every throwaway record is found, and no real record is touched.

Offline, on tests/spoolman_extra_fake.SpoolmanHTTPFake (its vendor list, its
archived spools and Spoolman's delete rules: a filament with a spool on it is
refused, a vendor is deleted and its filaments lose their manufacturer). The
fake stands in for requests.get / requests.delete only inside each test; no
test here sends a request.

What changed: the leftover sweep ran only with RUN_INTEGRATION, after the first
test; it listed spools without archived ones and matched them by comment alone,
so a spool made by throwaway_spool_with_extras (no comment) or archived by its
test was never found; it skipped vendors but the vendor-merge test's; and a
teardown delete that failed said nothing. Now a session sweep runs at the start
and end of every run that isn't --offline and reaches dev's Spoolman.
"""
from __future__ import annotations

import ast
import datetime
import pathlib

import pytest
import requests

import conftest
from spoolman_extra_fake import SpoolmanHTTPFake

URL = "http://spoolman.test:7913"
NOW = datetime.datetime(2026, 12, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
OLD = "2026-12-08T09:00:00Z"      # three hours before NOW
YOUNG = "2026-12-08T11:30:00Z"    # half an hour before NOW
P = conftest.TEST_RECORD_PREFIX


@pytest.fixture
def fake(monkeypatch):
    sm = SpoolmanHTTPFake()
    monkeypatch.setattr(conftest.requests, "get", sm.get)
    monkeypatch.setattr(conftest.requests, "delete", sm.delete)
    return sm


def _filament(sm, fid, name, vendor_id=None, registered=OLD):
    vendor = {"id": vendor_id, "name": sm.records["vendor"][vendor_id]["name"]} if vendor_id else None
    return sm.add("filament", fid, name=name, vendor=vendor, registered=registered)


def _spool(sm, sid, fid, comment=None, archived=False, registered=OLD):
    fil = sm.records["filament"][fid]
    return sm.add("spool", sid, filament={"id": fid, "name": fil.get("name")},
                  comment=comment, archived=archived, registered=registered)


def _deletes(sm):
    return [p.replace("/api/v1/", "") for p in sm.delete_log]


# ---------------------------------------------------------------------------
# What it matches
# ---------------------------------------------------------------------------

def test_a_killed_runs_records_go_spools_then_filaments_then_vendors(fake):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    _spool(fake, 300, 30)                        # no comment: throwaway_spool_with_extras' old way
    _spool(fake, 301, 30, archived=True)         # archived by its test

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["spool/300", "spool/301", "filament/30", "vendor/7"]
    assert res["refused"] == []
    assert len(res["deleted"]) == 4
    assert not fake.records["spool"] and not fake.records["filament"]
    assert 7 not in fake.records["vendor"]


def test_the_spool_list_is_read_with_archived_spools(fake):
    _filament(fake, 30, "Galaxy Black")
    _spool(fake, 300, 30, comment=f"Created by FCC integration test ({P}spool_ab12)", archived=True)

    conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["spool/300"]


def test_a_spool_is_found_by_its_comment_or_by_its_filaments_name(fake):
    _filament(fake, 30, "Galaxy Black")             # a real-looking filament
    _filament(fake, 31, f"{P}E2E Ruby Red_ab12cd34")  # the wizard test's
    _spool(fake, 300, 30, comment=f"Created by FCC integration test ({P}spool_1)")
    _spool(fake, 301, 31)

    conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["spool/300", "spool/301", "filament/31"]
    assert 30 in fake.records["filament"]


def test_nothing_without_the_prefix_is_touched(fake):
    fake.add("vendor", 1, name="Overture", registered=OLD)
    fake.add("vendor", 2, name="fcc_test_vendor", registered=OLD)        # the prefix, nearly
    _filament(fake, 30, "Galaxy Black", vendor_id=1)
    _filament(fake, 31, "Pytest-PLA LARGE-SPOOL-TEST BACKFILL-TEST")     # the old names
    _spool(fake, 300, 30, comment="bought at the fair")
    _spool(fake, 301, 31, comment="test spool", archived=True)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res == {"deleted": [], "refused": [], "young": 0, "kept": []}


def test_the_shared_test_vendor_stays(fake):
    fake.add("vendor", 41, name=conftest.SHARED_TEST_VENDOR, registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=41)
    _spool(fake, 300, 30)

    conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["spool/300", "filament/30"]
    assert 41 in fake.records["vendor"]


def test_a_test_vendor_holding_a_real_filament_stays_and_the_filament_keeps_it(fake):
    # Spoolman deletes a vendor that still has filaments and clears their
    # manufacturer: deleting this one would change a real filament.
    fake.add("vendor", 7, name=f"{P}e2e_vendor_ab12", registered=OLD)
    _filament(fake, 30, "Galaxy Black", vendor_id=7)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert fake.records["filament"][30]["vendor"]["id"] == 7
    # Said, with why (the review of Group 68, E6: it was left in silence).
    assert res["kept"] == [f"vendor #7 ('{P}e2e_vendor_ab12'): filament #30 ('Galaxy Black') is on it, "
                           f"without the prefix"]
    assert res["young"] == 0


@pytest.mark.parametrize("names, said", [
    (["Silk Gold", "Rose"], "filaments #30 ('Silk Gold') and #31 ('Rose') are on it, without the prefix"),
    (["A", "B", "C", "D", "E"], "filaments #30 ('A'), #31 ('B'), #32 ('C') and 2 more are on it, "
                                "without the prefix"),
])
def test_a_kept_test_vendor_names_every_real_filament_on_it(fake, names, said):
    """The end check of Group 68 (C1): a kept vendor said only "a filament without the
    prefix is on it", and the summary told a person to delete it by hand, which clears
    that filament's manufacturer. It names them now, as a teardown's warning does."""
    fake.add("vendor", 7, name=f"{P}e2e_vendor_ab12", registered=OLD)
    for i, name in enumerate(names):
        _filament(fake, 30 + i, name, vendor_id=7)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["kept"] == [f"vendor #7 ('{P}e2e_vendor_ab12'): {said}"]


def test_a_test_vendor_with_no_time_still_names_a_real_filament_on_it(fake):
    """C1: kept for its time, it said nothing of the real filament on it."""
    fake.add("vendor", 7, name=f"{P}e2e_vendor_ab12", registered=None)
    _filament(fake, 30, "Galaxy Black", vendor_id=7)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["kept"] == [f"vendor #7 ('{P}e2e_vendor_ab12'): Spoolman gave no time FCC can read for it, "
                           f"and filament #30 ('Galaxy Black') is on it, without the prefix"]


def test_a_record_less_than_an_hour_old_stays(fake):
    # Another run going at the same time keeps its live records.
    fake.add("vendor", 7, name=f"{P}g66_9 merged_ab12", registered=YOUNG)
    _filament(fake, 30, f"{P}filament_young", vendor_id=7, registered=YOUNG)
    _spool(fake, 300, 30, registered=YOUNG)
    _filament(fake, 31, f"{P}filament_old")          # old, but its spool is young
    _spool(fake, 301, 31, registered=YOUNG)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["deleted"] == [] and res["refused"] == [] and res["kept"] == []
    assert res["young"] == 5       # two spools, two filaments and the vendor, each counted (E6)


def test_the_hour_is_counted_to_the_second(fake):
    _filament(fake, 30, f"{P}filament_ab12", registered="2026-12-08T10:59:59Z")
    _filament(fake, 31, f"{P}filament_cd34", registered="2026-12-08T11:00:01Z")

    conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/30"]


def test_a_record_whose_time_cant_be_read_stays(fake):
    _filament(fake, 30, f"{P}filament_a", registered=None)
    _filament(fake, 31, f"{P}filament_b", registered="yesterday")
    _filament(fake, 32, f"{P}filament_c", registered="2026-12-08T09:00:00")   # no zone: read as UTC

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/32"]
    # Kept and said, never counted young (E6: no later sweep deletes them either).
    assert res["kept"] == [f"filament #30 ('{P}filament_a'): Spoolman gave no time FCC can read for it",
                           f"filament #31 ('{P}filament_b'): Spoolman gave no time FCC can read for it"]
    assert res["young"] == 0


def test_a_kept_spool_keeps_its_filament_and_vendor_and_each_says_why(fake):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    _spool(fake, 300, 30, registered="soon")

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["kept"] == [
        f"spool #300 ('{P}filament_ab12'): Spoolman gave no time FCC can read for it",
        f"filament #30 ('{P}filament_ab12'): a spool on it is kept",
        f"vendor #7 ('{P}cascade_vendor_ab12'): a filament on it is kept",
    ]
    assert res["young"] == 0 and res["refused"] == []


def test_a_young_spool_makes_its_old_filament_and_vendor_young_not_kept(fake):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    _spool(fake, 300, 30, registered=YOUNG)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["young"] == 3 and res["kept"] == []


# ---------------------------------------------------------------------------
# What Spoolman refuses, and a list it can't read
# ---------------------------------------------------------------------------

def test_a_refused_spool_keeps_its_filament_and_vendor_untried_and_says_so(fake):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    _spool(fake, 300, 30)
    fake.script("DELETE", "/api/v1/spool/300", (500, {"message": "database is locked"}))

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["spool/300"]
    assert res["deleted"] == []
    assert any("spool #300" in r and "HTTP 500" in r and "database is locked" in r for r in res["refused"])
    assert any("filament #30" in r and "not tried" in r for r in res["refused"])
    assert any("vendor #7" in r and "not tried" in r for r in res["refused"])


def test_a_delete_with_no_answer_is_refused_and_the_rest_goes_on(fake):
    _filament(fake, 30, f"{P}filament_a")
    _filament(fake, 31, f"{P}filament_b")
    fake.script("DELETE", "/api/v1/filament/30", requests.exceptions.ReadTimeout("slow"))

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/30", "filament/31"]
    assert any("filament #30" in r and "no answer (ReadTimeout)" in r for r in res["refused"])
    assert len(res["deleted"]) == 1


def test_a_record_gone_already_counts_as_deleted(fake):
    _filament(fake, 30, f"{P}filament_a")
    fake.script("DELETE", "/api/v1/filament/30", (404, {"message": "No filament with ID 30 found."}))

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert res["refused"] == [] and len(res["deleted"]) == 1


@pytest.mark.parametrize("answer", [(503, {"message": "busy"}), (200, {"not": "a list"}),
                                    requests.exceptions.ConnectionError("down")])
def test_a_list_it_cant_read_deletes_nothing(fake, answer):
    _filament(fake, 30, f"{P}filament_a")
    _spool(fake, 300, 30)
    fake.script("GET", "/api/v1/filament", answer)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert set(res) == {"unread"} and "filament list" in res["unread"]


# ---------------------------------------------------------------------------
# A record that changed after the list was read (the review of Group 68, E2)
# ---------------------------------------------------------------------------
#
# The sweep deleted by the id the list gave. Dev's Spoolman gives a deleted
# highest id to the next record made, so by the time of the delete the number
# could name a record made since: another run's, or a person's.

def _swap_in(fake, monkeypatch, entity, eid, **now_there):
    """When the sweep reads `entity` #eid again, the planned record is gone and
    a record made since holds its number (dev's Spoolman gives a deleted
    highest id to the next record made)."""
    real_get, done = fake.get, []

    def get(url, **kw):
        if str(url).endswith(f"/api/v1/{entity}/{eid}") and not done:
            done.append(True)
            fake.records[entity].pop(eid, None)
            fake.add(entity, eid, **now_there)
        return real_get(url, **kw)

    monkeypatch.setattr(conftest.requests, "get", get)


# The check of the review, L2: a record of another `registered` under the
# number was "kept", so the summary told a person to delete it by hand (another
# run's live throwaway, or a person's record named by the test's old name) and
# said the record above it couldn't be deleted. The planned record is gone.

def test_a_number_given_again_meanwhile_is_the_planned_record_gone_and_said_nowhere(fake, monkeypatch):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    # Read again, #30 is a person's filament made a minute ago, on no vendor.
    _swap_in(fake, monkeypatch, "filament", 30, name="Galaxy Black", vendor=None,
             registered="2026-12-08T11:59:00Z")

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["vendor/7"]                  # nothing is on it now
    assert fake.records["filament"][30]["name"] == "Galaxy Black"
    assert res == {"deleted": [f"vendor #7 ('{P}cascade_vendor_ab12')"], "refused": [], "young": 0,
                   "kept": []}


def test_a_filament_given_a_freed_number_under_the_vendor_keeps_the_vendor(fake, monkeypatch):
    # The same, with the person's new #30 filed under the test's vendor: the
    # number in the sweep's "gone" list vouches for nothing (L1, L2).
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    _swap_in(fake, monkeypatch, "filament", 30, name="Silk Gold",
             vendor={"id": 7, "name": f"{P}cascade_vendor_ab12"}, registered="2026-12-08T11:59:00Z")

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert fake.records["filament"][30]["vendor"]["id"] == 7
    assert res["kept"] == [f"vendor #7 ('{P}cascade_vendor_ab12'): filament #30 ('Silk Gold') was put on "
                           f"it after the sweep read the list"]


def test_another_runs_test_record_under_the_number_is_left_to_its_own_age(fake, monkeypatch):
    _filament(fake, 30, f"{P}filament_ab12")
    _swap_in(fake, monkeypatch, "filament", 30, name=f"{P}filament_new", registered=YOUNG)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res == {"deleted": [], "refused": [], "young": 0, "kept": []}
    later = conftest.run_test_record_sweep(URL, now=NOW + datetime.timedelta(hours=2))
    assert later["deleted"] == [f"filament #30 ('{P}filament_new')"]


def test_two_runs_sweeping_at_once_each_says_only_what_it_did(fake, monkeypatch):
    # Run A reads its three lists; run B's whole sweep runs, then B's first
    # test makes its throwaway filament and spool, which dev numbers #30 and
    # #50 again; then A goes on with its plan.
    _filament(fake, 29, "Galaxy Black")
    _spool(fake, 49, 29, comment="bought at the fair")
    _filament(fake, 30, f"{P}filament_ab12")
    _spool(fake, 50, 30)                                    # a killed run's
    real_get, run_b = fake.get, {}

    def get(url, **kw):
        answer = real_get(url, **kw)
        if str(url).endswith("/api/v1/vendor") and not run_b:
            run_b["res"] = None                             # B's own list reads pass through
            run_b["res"] = conftest.run_test_record_sweep(URL, now=NOW + datetime.timedelta(seconds=1))
            _filament(fake, 30, f"{P}filament_runb_1234abcd", registered="2026-12-08T12:00:01Z")
            _spool(fake, 50, 30, comment=f"Created by FCC integration test ({P}spool_runb)",
                   registered="2026-12-08T12:00:01Z")
        return answer

    monkeypatch.setattr(conftest.requests, "get", get)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert run_b["res"]["deleted"] == [f"spool #50 ('{P}filament_ab12')", f"filament #30 ('{P}filament_ab12')"]
    assert _deletes(fake) == ["spool/50", "filament/30"]   # B's; nothing of B's new records
    assert res == {"deleted": [], "refused": [], "young": 0, "kept": []}
    assert conftest.sweep_summary_lines([("start", res)]) == []
    assert P in fake.records["spool"][50]["comment"]
    assert fake.records["filament"][30]["name"] == f"{P}filament_runb_1234abcd"


def test_a_record_that_lost_the_prefix_meanwhile_is_kept(fake):
    _filament(fake, 30, f"{P}filament_ab12")
    fake.script("GET", "/api/v1/filament/30", (200, {"id": 30, "name": "Galaxy Black", "registered": OLD}))

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["kept"] == [f"filament #30 ('{P}filament_ab12'): it no longer carries the prefix"]


def test_a_record_gone_meanwhile_is_passed_over_and_what_held_it_goes(fake, monkeypatch):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    _spool(fake, 300, 30)
    real_get = fake.get

    def get(url, **kw):
        if str(url).endswith("/api/v1/spool/300"):
            fake.records["spool"].pop(300, None)       # its own test's teardown, just now
        return real_get(url, **kw)

    monkeypatch.setattr(conftest.requests, "get", get)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/30", "vendor/7"]     # spool 300's own delete isn't sent
    assert res["deleted"] == [f"filament #30 ('{P}filament_ab12')", f"vendor #7 ('{P}cascade_vendor_ab12')"]
    assert res["refused"] == [] and res["kept"] == []


class _NotJson:
    status_code, ok, text = 200, True, "<html>"

    def json(self):
        raise ValueError("not JSON")


@pytest.mark.parametrize("answer, words", [
    ((503, {"message": "busy"}), "HTTP 503"),
    (requests.exceptions.ConnectionError("down"), "no answer (ConnectionError)"),
    ((200, {"id": 31, "name": f"{P}filament_ab12"}), "an answer that wasn't the record"),
    (_NotJson(), "an answer that wasn't JSON"),
])
def test_a_record_it_cant_read_again_is_refused_and_what_holds_it_untried(fake, answer, words):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    fake.script("GET", "/api/v1/filament/30", answer)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["refused"][0].startswith(f"filament #30 ('{P}filament_ab12'): couldn't read it again "
                                        f"before deleting it")
    assert words in res["refused"][0]
    assert res["refused"][1] == (f"vendor #7 ('{P}cascade_vendor_ab12'): not tried, since a filament "
                                 f"on it is still there")


# 30: the number the sweep just freed, which dev's Spoolman gives to the next
# filament made (the check of the review, L1: read by number, it counted as one
# the sweep deleted, and the vendor went, clearing the person's manufacturer).
@pytest.mark.parametrize("number", [31, 30])
def test_a_vendor_that_gained_a_filament_meanwhile_is_kept_and_the_filament_keeps_it(fake, monkeypatch, number):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    real_delete = fake.delete

    def delete(url, **kw):
        answer = real_delete(url, **kw)
        if str(url).endswith("/api/v1/filament/30"):
            # A person files a real one under it.
            _filament(fake, number, "Galaxy Black", vendor_id=7, registered="2026-12-08T12:00:01Z")
        return answer

    monkeypatch.setattr(conftest.requests, "delete", delete)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/30"]
    assert fake.records["filament"][number]["vendor"]["id"] == 7
    assert res["kept"] == [f"vendor #7 ('{P}cascade_vendor_ab12'): filament #{number} ('Galaxy Black') was "
                           f"put on it after the sweep read the list"]


def test_a_vendors_filaments_are_read_by_its_id_and_checked_by_their_own(fake, monkeypatch):
    # A Spoolman that ignores vendor.id answers every filament: only those
    # whose own vendor is this one hold it.
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    fake.add("vendor", 1, name="Overture", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    _filament(fake, 40, "Galaxy Black", vendor_id=1)
    urls = []
    real_get = fake.get

    def get(url, **kw):
        urls.append(str(url))
        return real_get(url, **kw)

    monkeypatch.setattr(conftest.requests, "get", get)

    conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/30", "vendor/7"]
    assert urls[-2:] == [f"{URL}/api/v1/vendor/7", f"{URL}/api/v1/filament?vendor.id=7"]


def test_a_vendor_whose_filaments_cant_be_read_again_is_refused(fake):
    fake.add("vendor", 7, name=f"{P}cascade_vendor_ab12", registered=OLD)
    _filament(fake, 30, f"{P}filament_ab12", vendor_id=7)
    listed = [dict(fake.records["filament"][30])]
    fake.script("GET", "/api/v1/filament", (200, listed), (503, {"message": "busy"}))

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/30"]
    assert 7 in fake.records["vendor"]
    assert res["refused"] == [f"vendor #7 ('{P}cascade_vendor_ab12'): couldn't read its filaments "
                              f"again before deleting it (HTTP 503)"]


# ---------------------------------------------------------------------------
# When it runs, and what the run's summary says
# ---------------------------------------------------------------------------

def test_the_sweep_runs_only_when_devs_spoolman_answers_its_ping(fake, monkeypatch):
    monkeypatch.setitem(conftest._SWEEP, "results", [])
    _filament(fake, 30, f"{P}filament_a", registered="2026-01-01T00:00:00Z")   # old at any real now

    fake.script("GET", "/api/v1/health", requests.exceptions.ConnectTimeout("off"))
    conftest._sweep_dev_spoolman("start", URL)
    fake.script("GET", "/api/v1/health", (502, {"message": "bad gateway"}))
    conftest._sweep_dev_spoolman("start", URL)
    assert fake.gets == ["/api/v1/health", "/api/v1/health"]
    assert conftest._SWEEP["results"] == [] and fake.delete_log == []

    fake.script("GET", "/api/v1/health", (200, {"status": "healthy"}))
    conftest._sweep_dev_spoolman("end", URL)
    assert _deletes(fake) == ["filament/30"]
    (when, res), = conftest._SWEEP["results"]
    assert when == "end" and len(res["deleted"]) == 1


def test_the_sweep_fixture_runs_nothing_under_offline():
    """Its first statement returns under --offline, before any request (the
    socket guard would refuse one anyway, but the promise is that nothing is
    tried)."""
    tree = ast.parse(pathlib.Path(conftest.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_sweep_test_records")
    first = fn.body[1] if isinstance(fn.body[0], ast.Expr) else fn.body[0]   # past the docstring
    assert isinstance(first, ast.If)
    assert ast.unparse(first.test) == "_offline_mode(request.config)"
    assert [type(s).__name__ for s in first.body] == ["Expr", "Return"]
    decorator = ast.unparse(fn.decorator_list[0])
    assert "scope='session'" in decorator and "autouse=True" in decorator


def test_the_old_per_test_sweep_is_gone():
    assert not hasattr(conftest, "_cleanup_orphan_test_records")


def test_the_summary_names_what_was_deleted_refused_left_and_kept():
    lines = conftest.sweep_summary_lines([
        ("start", {"deleted": ["spool #300 ('__fcc_test_filament_a')"], "refused": [], "young": 0,
                   "kept": []}),
        ("start", {"deleted": [], "refused": [], "young": 0, "kept": []}),
        ("end", {"deleted": [], "refused": ["filament #30 ('__fcc_test_x'): HTTP 500: locked"], "young": 2,
                 "kept": ["vendor #7 ('__fcc_test_v'): filament #30 ('Galaxy Black') is on it, without "
                          "the prefix",
                          "filament #31 ('__fcc_test_y'): Spoolman gave no time FCC can read for it"]}),
        ("end", {"unread": "its spool list answered HTTP 503"}),
    ])
    assert lines == [
        "🧹 The test-record sweep at the start of the run deleted 1 left-over record(s): "
        "spool #300 ('__fcc_test_filament_a').",
        "🧹 The test-record sweep at the end of the run couldn't delete 1: "
        "filament #30 ('__fcc_test_x'): HTTP 500: locked.",
        "🧹 The test-record sweep at the end of the run left 2 test record(s) less than an hour "
        "old (a live run's, maybe this one's): a later run's sweep deletes them if they are still there.",
        "🧹 The test-record sweep at the end of the run kept 2 record(s) that no sweep deletes as "
        "they are: vendor #7 ('__fcc_test_v'): filament #30 ('Galaxy Black') is on it, without the "
        "prefix; filament #31 ('__fcc_test_y'): Spoolman gave no time FCC can read for it. Look at them "
        "in dev's Spoolman, and delete any that are a test's by hand, but a vendor only once no "
        "filament is on it: Spoolman deletes a vendor that still has filaments and clears their "
        "manufacturer, so move a filament that isn't a test's to its own manufacturer first.",
        "🧹 The test-record sweep at the end of the run couldn't read dev's Spoolman "
        "(its spool list answered HTTP 503), so it deleted nothing.",
    ]


# ---------------------------------------------------------------------------
# A test's own teardown
# ---------------------------------------------------------------------------

def test_a_teardown_delete_spoolman_refused_is_a_warning(fake):
    _filament(fake, 30, f"{P}filament_a")
    _spool(fake, 300, 30)
    with pytest.warns(pytest.PytestWarning, match=r"throwaway filament #30 .*HTTP 403"):
        conftest._delete_record(URL, "filament", 30)     # a spool is still on it


def test_a_teardown_delete_with_no_answer_is_a_warning(fake):
    _filament(fake, 30, f"{P}filament_a")
    _spool(fake, 300, 30)
    fake.script("DELETE", "/api/v1/spool/300", requests.exceptions.ReadTimeout("slow"))
    with pytest.warns(pytest.PytestWarning, match=r"throwaway spool #300 .*no answer"):
        conftest._delete_record(URL, "spool", 300)


def test_a_teardown_delete_of_a_record_gone_already_says_nothing(fake, recwarn):
    conftest._delete_record(URL, "spool", 300)     # Spoolman's 404
    _filament(fake, 30, f"{P}filament_a")
    conftest._delete_record(URL, "filament", 30)
    assert not [w for w in recwarn if issubclass(w.category, pytest.PytestWarning)]
    assert 30 not in fake.records["filament"]
    assert _deletes(fake) == ["filament/30"]       # nothing is sent for a record that is gone


# The review of Group 68, E2: a teardown deleted by id, and the id may name a
# record made since (a test that deleted its own record, then dev's Spoolman
# giving that highest id to the next one made).

def test_a_teardown_takes_the_record_the_test_made(fake, recwarn):
    made = _filament(fake, 30, f"{P}filament_a")
    made = dict(made, registered="2026-12-08T09:00:00.000000+00:00")   # spelt another way
    conftest._delete_record(URL, "filament", 30, made=made)
    assert _deletes(fake) == ["filament/30"]
    assert not [w for w in recwarn if issubclass(w.category, pytest.PytestWarning)]


@pytest.mark.parametrize("now_there", [
    {"name": "Galaxy Black", "registered": YOUNG},          # a person's, made since
    {"name": f"{P}filament_new", "registered": YOUNG},      # another run's, made since
])
def test_a_teardown_never_takes_a_record_made_since_under_the_number(fake, recwarn, now_there):
    made = {"id": 30, "name": f"{P}filament_a", "registered": OLD}
    fake.add("filament", 30, **now_there)
    conftest._delete_record(URL, "filament", 30, made=made)
    assert fake.delete_log == [] and 30 in fake.records["filament"]
    assert not [w for w in recwarn if issubclass(w.category, pytest.PytestWarning)]   # its own is gone


def test_a_teardown_given_only_an_id_takes_only_a_prefixed_record(fake):
    _filament(fake, 30, "Galaxy Black")
    _filament(fake, 31, f"{P}filament_a")
    _spool(fake, 300, 30, comment="bought at the fair")
    _spool(fake, 301, 30, comment=f"Created by FCC integration test ({P}spool_1)")
    for entity, eid in (("filament", 30), ("filament", 31), ("spool", 300), ("spool", 301)):
        conftest._delete_record(URL, entity, eid)
    assert _deletes(fake) == ["filament/31", "spool/301"]


def test_a_teardown_says_so_when_the_record_lost_the_prefix_and_leaves_it(fake):
    made = {"id": 30, "name": f"{P}filament_a", "registered": OLD}
    fake.add("filament", 30, name="Galaxy Black", registered=OLD)    # the same second
    with pytest.warns(pytest.PytestWarning, match=r"Left the throwaway filament #30 .*no longer carries"):
        conftest._delete_record(URL, "filament", 30, made=made)
    assert fake.delete_log == []


def test_a_teardown_that_cant_read_the_record_says_so_and_sends_nothing(fake):
    _filament(fake, 30, f"{P}filament_a")
    fake.script("GET", "/api/v1/filament/30", (503, {"message": "busy"}))
    with pytest.warns(pytest.PytestWarning, match=r"Couldn't read the throwaway filament #30 .*HTTP 503"):
        conftest._delete_record(URL, "filament", 30, made=fake.records["filament"][30])
    assert fake.delete_log == []


# The review of Group 68's check, L1: a teardown deleted a test's vendor
# without looking at its filaments, and Spoolman clears the manufacturer of
# every filament on a vendor it deletes.

def test_a_teardown_leaves_a_vendor_a_filament_is_on_and_says_so(fake):
    made = fake.add("vendor", 7, name=f"{P}backfill_vendor_ab12cd34", registered=YOUNG)
    _filament(fake, 31, "Silk Gold", vendor_id=7, registered=YOUNG)     # a person's, filed under it
    with pytest.warns(pytest.PytestWarning,
                      match=r"Left the throwaway vendor #7 .*filament #31 \('Silk Gold'\) is on it"):
        conftest._delete_record(URL, "vendor", 7, made=dict(made))
    assert fake.delete_log == []
    assert fake.records["filament"][31]["vendor"]["id"] == 7


def test_a_teardown_names_every_filament_on_a_vendor_it_leaves(fake):
    made = fake.add("vendor", 7, name=f"{P}backfill_vendor_ab12cd34", registered=YOUNG)
    for fid in (31, 32, 33, 34, 35):
        _filament(fake, fid, f"Silk {fid}", vendor_id=7, registered=YOUNG)
    with pytest.warns(pytest.PytestWarning) as caught:
        conftest._delete_record(URL, "vendor", 7, made=dict(made))
    words = str(caught[0].message)
    assert ("filaments #31 ('Silk 31'), #32 ('Silk 32'), #33 ('Silk 33') and 2 more are on it, and "
            "deleting the vendor would clear their manufacturer.") in words
    assert fake.delete_log == []


def test_a_teardown_deletes_a_vendor_nothing_is_on(fake, recwarn):
    made = fake.add("vendor", 7, name=f"{P}backfill_vendor_ab12cd34", registered=YOUNG)
    fake.add("vendor", 8, name="Overture", registered=OLD)
    _filament(fake, 31, "Galaxy Black", vendor_id=8)       # a Spoolman that answers every filament
    conftest._delete_record(URL, "vendor", 7, made=dict(made))
    assert _deletes(fake) == ["vendor/7"]
    assert fake.records["filament"][31]["vendor"]["id"] == 8
    assert not [w for w in recwarn if issubclass(w.category, pytest.PytestWarning)]


def test_a_teardown_that_cant_read_a_vendors_filaments_leaves_it_and_says_so(fake):
    made = fake.add("vendor", 7, name=f"{P}backfill_vendor_ab12cd34", registered=YOUNG)
    fake.script("GET", "/api/v1/filament", (503, {"message": "busy"}))
    with pytest.warns(pytest.PytestWarning,
                      match=r"Left the throwaway vendor #7 .*couldn't read its filaments \(HTTP 503\)"):
        conftest._delete_record(URL, "vendor", 7, made=dict(made))
    assert fake.delete_log == []


def test_every_teardown_that_has_its_record_hands_it_over():
    """The throwaway fixtures and the tests that make their own records with a
    POST pass Spoolman's answer as `made`; only the wizard's, which finds its
    records by name, has none."""
    def calls_in(tree):
        return [c for c in ast.walk(tree) if isinstance(c, ast.Call)
                and ast.unparse(c.func) in ("_delete_record", "conftest._delete_record")]

    tree = ast.parse(pathlib.Path(conftest.__file__).read_text(encoding="utf-8"))
    fixtures = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ("throwaway_filament", "throwaway_spool", "throwaway_spool_with_extras"):
        calls = calls_in(fixtures[name])
        assert calls and all(any(k.arg == "made" for k in c.keywords) for c in calls), name
    for name in ("test_backfill_spool_weights.py", "test_large_spool_weight_tracking.py"):
        calls = calls_in(ast.parse((TESTS / name).read_text(encoding="utf-8")))
        assert calls and all(any(k.arg == "made" for k in c.keywords) for c in calls), name


def test_a_spool_made_with_extras_carries_the_prefix_unless_the_test_sends_a_comment():
    body = conftest._extras_spool_payload(30, {"container_slot": "2", "flag": True, "n": 3})
    assert body["filament_id"] == 30 and body["initial_weight"] == 1000 and body["used_weight"] == 0
    assert P in body["comment"]
    assert body["extra"] == {"container_slot": '"2"', "flag": "true", "n": "3"}

    own = conftest._extras_spool_payload(30, None, comment="mine", location="LR-MDB-1")
    assert own["comment"] == "mine" and own["location"] == "LR-MDB-1" and own["extra"] == {}


# ---------------------------------------------------------------------------
# The records the tests make carry the prefix; no test changes a real vendor
# ---------------------------------------------------------------------------

TESTS = pathlib.Path(__file__).resolve().parent


def test_the_old_names_are_gone_from_the_tests():
    for name in ("test_backfill_spool_weights.py", "test_large_spool_weight_tracking.py",
                 "test_wizard_e2e.py"):
        text = (TESTS / name).read_text(encoding="utf-8")
        for old in ('"BACKFILL-TEST"', '"BACKFILL-TEST-NO-INHERIT"', '"LARGE-SPOOL-TEST"',
                    '"#wiz-fil-color_name", "E2E Ruby Red"'):
            assert old not in text, f"{name} still names a record {old}"
    assert not (TESTS / "debug_console.py").exists()


def test_the_backfill_test_is_integration_and_reads_no_real_vendor():
    text = (TESTS / "test_backfill_spool_weights.py").read_text(encoding="utf-8")
    tree = ast.parse(text)
    marks = [ast.unparse(n.value) for n in tree.body
             if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "pytestmark" for t in n.targets)]
    assert marks == ["pytest.mark.integration"]
    # It never reads dev's vendor list for a vendor to borrow, nor PATCHes a record.
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    gets = [ast.unparse(c.args[0]) for c in calls
            if ast.unparse(c.func) == "requests.get" and c.args]
    assert not [g for g in gets if g.rstrip("'\"").endswith("/api/v1/vendor")], gets
    assert not [c for c in calls if ast.unparse(c.func) == "requests.patch"]
    assert "_ensure_test_vendor" in text
