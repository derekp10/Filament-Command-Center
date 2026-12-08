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
    assert res == {"deleted": [], "refused": [], "young": 0}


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

    conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert fake.records["filament"][30]["vendor"]["id"] == 7


def test_a_record_less_than_an_hour_old_stays(fake):
    # Another run going at the same time keeps its live records.
    fake.add("vendor", 7, name=f"{P}g66_9 merged_ab12", registered=YOUNG)
    _filament(fake, 30, f"{P}filament_young", vendor_id=7, registered=YOUNG)
    _spool(fake, 300, 30, registered=YOUNG)
    _filament(fake, 31, f"{P}filament_old")          # old, but its spool is young
    _spool(fake, 301, 31, registered=YOUNG)

    res = conftest.run_test_record_sweep(URL, now=NOW)

    assert fake.delete_log == []
    assert res["deleted"] == [] and res["refused"] == []
    assert res["young"] == 4       # two spools, two filaments; the vendor holds a young filament


def test_the_hour_is_counted_to_the_second(fake):
    _filament(fake, 30, f"{P}filament_ab12", registered="2026-12-08T10:59:59Z")
    _filament(fake, 31, f"{P}filament_cd34", registered="2026-12-08T11:00:01Z")

    conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/30"]


def test_a_record_whose_time_cant_be_read_stays(fake):
    _filament(fake, 30, f"{P}filament_a", registered=None)
    _filament(fake, 31, f"{P}filament_b", registered="yesterday")
    _filament(fake, 32, f"{P}filament_c", registered="2026-12-08T09:00:00")   # no zone: read as UTC

    conftest.run_test_record_sweep(URL, now=NOW)

    assert _deletes(fake) == ["filament/32"]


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


def test_the_summary_names_what_was_deleted_refused_and_left():
    lines = conftest.sweep_summary_lines([
        ("start", {"deleted": ["spool #300 ('__fcc_test_filament_a')"], "refused": [], "young": 0}),
        ("start", {"deleted": [], "refused": [], "young": 0}),
        ("end", {"deleted": [], "refused": ["filament #30 ('__fcc_test_x'): HTTP 500: locked"], "young": 2}),
        ("end", {"unread": "its spool list answered HTTP 503"}),
    ])
    assert lines == [
        "🧹 The test-record sweep at the start of the run deleted 1 left-over record(s): "
        "spool #300 ('__fcc_test_filament_a').",
        "🧹 The test-record sweep at the end of the run couldn't delete 1: "
        "filament #30 ('__fcc_test_x'): HTTP 500: locked.",
        "🧹 The test-record sweep at the end of the run left 2 test record(s) less than an hour "
        "old (a live run's, maybe this one's): a later run's sweep deletes them if they are still there.",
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
    fake.script("DELETE", "/api/v1/spool/300", requests.exceptions.ReadTimeout("slow"))
    with pytest.warns(pytest.PytestWarning, match=r"throwaway spool #300 .*no answer"):
        conftest._delete_record(URL, "spool", 300)


def test_a_teardown_delete_of_a_record_gone_already_says_nothing(fake, recwarn):
    conftest._delete_record(URL, "spool", 300)     # Spoolman's 404
    _filament(fake, 30, f"{P}filament_a")
    conftest._delete_record(URL, "filament", 30)
    assert not [w for w in recwarn if issubclass(w.category, pytest.PytestWarning)]
    assert 30 not in fake.records["filament"]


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
