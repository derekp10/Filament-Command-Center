"""Group 67.3 (C6): a filament or vendor write waits 15 s, as a spool write does, and
one whose answer was lost is read back once before it is called failed.

spoolman_api.update_filament and update_vendor PATCHed with a 2 s timeout, a READ
timeout: the request had gone out, and a slow Spoolman (one waiting on its database)
showed a failure for a write that landed. Ten callers have no read-back of their own,
so a person saw "couldn't save" and saved again, or gave up on a change Spoolman had.

Now both wait 15 s, and a lost answer (no answer in time, a dropped or cut-off
connection, a 200 that isn't JSON: spoolman_api.write_may_have_landed) is read back
raw, once, inside the helper. When every field sent reads back as sent (vendor_id as
the record's vendor.id, a number within a millionth, text exactly, an extra as the
JSON it holds, a clear as blank or gone) the write counts as saved, with a hub.log
WARNING saying its answer was lost. Anything else stays a failure, as before: one that
doesn't hold what was sent, one FCC can't compare, a read-back that fails. A refusal
Spoolman answered, FCC's own, and a request that never connected are never read back.
The manufacturer merge reads its own writes back, in its own order, inside
spoolman_api.caller_reads_back().

On the repo's Spoolman fake (tests/spoolman_extra_fake.py): `lose_answer` lands the
write, then raises; a scripted exception raises with nothing written. RED on 508843bc
where the case says so (the base read nothing back, and waited 2 s).
"""
from __future__ import annotations

import json
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import app as flask_app  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SM = "http://spoolman.test:7913"
LOST = requests.exceptions.ReadTimeout(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Read timed out. (read timeout=15)")
NEVER_SENT = requests.exceptions.ConnectionError(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Max retries exceeded with url: /api/v1/filament/12 "
    "(Caused by NewConnectionError('Failed to establish a new connection: [WinError 10061]'))")
LOCKED = {"message": "database is locked"}
FIL = "/api/v1/filament/12"
VEN = "/api/v1/vendor/4"


def _text_fields(*keys):
    return [{"key": k, "field_type": "text", "name": k} for k in keys]


@pytest.fixture
def sm(monkeypatch):
    fake = SpoolmanHTTPFake(fields={"filament": _text_fields("nozzle_temp_max", "original_color"),
                                    "vendor": _text_fields("website")})
    fake.add("vendor", 4, name="Prusament", empty_spool_weight=193, extra={"website": json.dumps("https://a.test")})
    fake.add("vendor", 5, name="Sunlu", empty_spool_weight=150, extra={})
    fake.add("filament", 12, name="Galaxy Black", material="PLA", color_hex="222222", spool_weight=193,
             density=1.24, vendor={"id": 4, "name": "Prusament"},
             extra={"nozzle_temp_max": json.dumps("230"), "original_color": json.dumps("Galaxy Black")})
    timeouts = []
    plain_patch = fake.patch

    def patch(url, json=None, timeout=None, **kw):  # noqa: A002 (requests' own name)
        timeouts.append(timeout)
        return plain_patch(url, json=json, timeout=timeout, **kw)
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    monkeypatch.setattr(spoolman_api.requests, "patch", patch)
    monkeypatch.setattr(spoolman_api, "_RAW_EXTRAS_RETRY_DELAY_S", 0)
    monkeypatch.setattr(spoolman_api, "LAST_SPOOLMAN_ERROR", None)
    for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
        getattr(spoolman_api, name).clear()
    hub = []
    for level in ("info", "warning", "error"):
        monkeypatch.setattr(state.logger, level,
                            lambda msg, *a, _lv=level.upper(), **k: hub.append((_lv, str(msg))))
    fake.timeouts, fake.hub = timeouts, hub
    return fake


def _record_reads(fake, path):
    return [g for g in fake.gets if g.split("?")[0].rstrip("/").endswith(path)]


def _warnings(fake):
    return [line for lv, line in fake.hub if lv == "WARNING"]


WRITES = [
    ("filament", FIL, lambda: spoolman_api.update_filament(
        12, {"name": "Galaxy Black II", "density": 1.25, "extra": {"nozzle_temp_max": "235"}})),
    ("vendor", VEN, lambda: spoolman_api.update_vendor(
        4, {"empty_spool_weight": 200, "extra": {"website": "https://b.test"}})),
]
WRITE_IDS = [w[0] for w in WRITES]


@pytest.mark.parametrize("entity, path, write", WRITES, ids=WRITE_IDS)
def test_a_write_waits_15_s(sm, entity, path, write):
    """RED on 508843bc: 2 s."""
    assert write() is not None
    assert sm.timeouts == [15], sm.timeouts


@pytest.mark.parametrize("entity, path, write", WRITES, ids=WRITE_IDS)
def test_a_lost_answer_that_landed_counts_as_saved(sm, entity, path, write):
    """RED on 508843bc: None, and the caller said it failed."""
    sm.lose_answer[("PATCH", path)] = LOST
    out = write()
    assert out is not None and out["id"] == (12 if entity == "filament" else 4), out
    assert spoolman_api.LAST_SPOOLMAN_ERROR is None
    if entity == "filament":
        assert out["name"] == "Galaxy Black II" and out["extra"]["nozzle_temp_max"] == json.dumps("235")
    else:
        assert out["empty_spool_weight"] == 200
    [line] = [w for w in _warnings(sm) if "counts as saved" in w]
    assert "Read timed out" in line, line


@pytest.mark.parametrize("entity, path, write", WRITES, ids=WRITE_IDS)
def test_a_lost_answer_that_didnt_land_stays_failed(sm, entity, path, write):
    sm.script("PATCH", path, LOST)          # raised with nothing written
    assert write() is None
    assert spoolman_api.LAST_SPOOLMAN_ERROR.startswith("HTTPConnectionPool")
    assert spoolman_api.write_may_have_landed(spoolman_api.LAST_SPOOLMAN_ERROR), "callers still say 'may have'"
    [line] = [w for w in _warnings(sm) if "left as failed" in w]
    assert "doesn't hold what was sent" in line, line


@pytest.mark.parametrize("answer", [(500, LOCKED), NEVER_SENT], ids=["refused", "never_connected"])
def test_a_write_that_never_landed_is_never_read_back(sm, answer):
    sm.script("PATCH", FIL, answer)
    assert spoolman_api.update_filament(12, {"name": "X"}) is None
    assert _record_reads(sm, FIL) == [], "no read-back of a refusal or of a request that never left"
    assert not [w for w in _warnings(sm) if "lost" in w]


def test_a_read_back_that_fails_leaves_it_failed(sm):
    sm.lose_answer[("PATCH", FIL)] = LOST
    sm.script("GET", FIL, requests.exceptions.ReadTimeout("read timed out (test)"))
    assert spoolman_api.update_filament(12, {"name": "Galaxy Black II"}) is None
    assert spoolman_api.LAST_SPOOLMAN_ERROR.startswith("HTTPConnectionPool")
    [line] = [w for w in _warnings(sm) if "reading it back failed" in w]
    assert "can't tell whether it saved" in line, line


def test_vendor_id_reads_back_as_the_records_vendor(sm):
    """Spoolman's record names its manufacturer as `vendor: {id}`; the write sent
    `vendor_id`. The fake keeps the key it was sent, so the read-back here answers
    as Spoolman does."""
    sm.script("PATCH", FIL, LOST)
    sm.script("GET", FIL, (200, {"id": 12, "name": "Galaxy Black", "vendor": {"id": 5, "name": "Sunlu"},
                                 "extra": {}}))
    out = spoolman_api.update_filament(12, {"vendor_id": 5})
    assert out is not None and out["vendor"]["id"] == 5, out
    sm.script("PATCH", FIL, LOST)
    sm.script("GET", FIL, (200, {"id": 12, "name": "Galaxy Black", "vendor": {"id": 4, "name": "Prusament"},
                                 "extra": {}}))
    assert spoolman_api.update_filament(12, {"vendor_id": 5}) is None


def test_a_clear_reads_back_gone(sm):
    sm.lose_answer[("PATCH", FIL)] = LOST
    out = spoolman_api.update_filament(12, {"comment": "kept",
                                            "extra": {"nozzle_temp_max": spoolman_api.DELETE_EXTRA_SENTINEL}})
    assert out is not None and "nozzle_temp_max" not in out["extra"], out
    assert out["extra"]["original_color"] == json.dumps("Galaxy Black"), "a sibling is kept"


def test_a_value_fcc_cant_compare_leaves_it_failed(sm):
    sm.script("PATCH", FIL, LOST)
    sm.script("GET", FIL, (200, {"id": 12, "name": ["not", "text"], "extra": {}}))
    assert spoolman_api.update_filament(12, {"name": "Galaxy Black II"}) is None
    [line] = [w for w in _warnings(sm) if "left as failed" in w]
    assert "couldn't compare" in line, line


def test_another_records_answer_is_no_read_back(sm):
    sm.script("PATCH", FIL, LOST)
    sm.script("GET", FIL, (200, {"id": 13, "name": "Galaxy Black II", "extra": {}}))
    assert spoolman_api.update_filament(12, {"name": "Galaxy Black II"}) is None


def test_a_caller_that_reads_its_own_back_gets_the_failure(sm):
    """The manufacturer merge (Group 66.9) reads a lost answer back itself, in order."""
    sm.lose_answer[("PATCH", FIL)] = LOST
    with spoolman_api.caller_reads_back():
        assert spoolman_api.update_filament(12, {"name": "Galaxy Black II"}) is None
    assert _record_reads(sm, FIL) == []
    sm.lose_answer[("PATCH", FIL)] = LOST
    assert spoolman_api.update_filament(12, {"name": "Galaxy Black III"}) is not None, "outside it, read back"


# --- through the doors -------------------------------------------------------------

@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as c:
        yield c


def test_a_quick_edit_whose_answer_was_lost_but_landed_says_saved(client, sm, monkeypatch):
    """/api/update_filament has no read-back of its own. RED on 508843bc: success false."""
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    sm.lose_answer[("PATCH", FIL)] = LOST
    d = client.post("/api/update_filament", json={"id": 12, "data": {"comment": "dried 4 h"}}).get_json()
    assert d["success"] is True, d
    assert sm.records["filament"][12]["comment"] == "dried 4 h"


def test_a_vendor_edit_whose_answer_was_lost_but_landed_says_saved(client, sm, monkeypatch):
    """PATCH /api/vendors/<id> has no read-back of its own. RED on 508843bc."""
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    sm.lose_answer[("PATCH", VEN)] = LOST
    r = client.patch("/api/vendors/4", json={"data": {"empty_spool_weight": 205}})
    d = r.get_json()
    assert r.status_code == 200 and d.get("success") is True, d
