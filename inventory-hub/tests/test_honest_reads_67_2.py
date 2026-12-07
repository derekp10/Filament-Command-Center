"""Group 67.2: a filament's spool list FCC couldn't read says "couldn't read",
never "no spools" (the task file's C3 and C4; Group 52's rule).

Every per-filament spool list read loosely: `/api/spools_by_filament` and the
weight backfill through Spoolman's deprecated `filament_id` alias (a Spoolman that
no longer knows it answers EVERY spool), `get_spools_for_filament` without
`allow_archived`, and each answered [] for a refused or failed read. So with
Spoolman not answering:
  - the filament window said "No spools found" (the page half is in
    test_honest_reads_67_2_page.py);
  - Delete this filament went straight on to delete the filament (Spoolman's own
    refusal to delete a filament that still has spools was all that kept them),
    and never deleted an archived spool, so the filament delete was refused;
  - the label flag flagged nothing and answered success;
  - the Prusament scan offered to overwrite the temps of a filament in use, and a
    spool list it couldn't read for its match read as "not in inventory yet",
    so the Add wizard opened to onboard an owned spool a second time;
  - the backfill, on a Spoolman without the alias, wrote every spool in the
    database.
Now one strict read, spoolman_api.read_filament_spools (Merge Filament's rules:
by `filament.id`, every entry a spool record of that filament), serves them all,
and each says "couldn't read" in words.

On the repo's Spoolman fake over HTTP (tests/spoolman_extra_fake.py), with
`filters` set as Spoolman 0.27 filters a list. Red on dev c35c9f17 (git archive):
every door's failed read, the alias, the archived spools and the Prusament reads.
"""
from __future__ import annotations

import json
import os
import sys
from unittest.mock import patch

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import app as flask_app  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SM = "http://spoolman.test:7913"
URL = "https://prusament.com/spool/17705/5b1a183b26/"
DOWN = "Spoolman isn't answering (test)"


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    return flask_app.test_client()


def _fake(filters=("filament.id",)):
    """Filament 12 with a spool in stock (#57) and an archived one (#58); filament 13
    with one (#70). By default this Spoolman filters by `filament.id` and no longer
    knows the deprecated `filament_id` alias, so a read by the alias gets every spool."""
    fake = SpoolmanHTTPFake(filters=filters)
    fake.add("vendor", 4, name="Prusament", empty_spool_weight=193)
    fake.add("filament", 12, name="Galaxy Black", spool_weight=193,
             vendor={"id": 4, "name": "Prusament", "empty_spool_weight": 193},
             settings_extruder_temp=210, settings_bed_temp=55,
             extra={"nozzle_temp_max": '"225"', "bed_temp_max": '"60"'})
    fake.add("filament", 13, name="Jet Black", vendor=None, extra={})
    fake.add("spool", 57, filament={"id": 12, "name": "Galaxy Black"}, location="SHELF-1",
             initial_weight=1000, used_weight=100, extra={"product_url": json.dumps(URL)})
    fake.add("spool", 58, filament={"id": 12, "name": "Galaxy Black"}, location="", archived=True,
             initial_weight=1000, used_weight=1000, extra={})
    fake.add("spool", 70, filament={"id": 13, "name": "Jet Black"}, location="SHELF-2",
             initial_weight=1000, used_weight=0, extra={})
    return fake


@pytest.fixture
def wire(monkeypatch):
    """wire(fake): every Spoolman request goes to `fake`; returns (fake, logged), the
    Activity Log lines as (message, level)."""
    logged = []

    def _wire(fake):
        monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
        monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
        monkeypatch.setattr(spoolman_api.requests, "patch", fake.patch)
        monkeypatch.setattr(spoolman_api.requests, "delete", fake.delete)
        monkeypatch.setattr(spoolman_api, "_RAW_EXTRAS_RETRY_DELAY_S", 0)
        monkeypatch.setattr(state, "add_log_entry",
                            lambda msg, *a, **k: logged.append((msg, a[0] if a else None)))
        for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
            getattr(spoolman_api, name, {}).clear()
        return fake, logged
    return _wire


def _spool_list_reads(fake):
    return [p for p in fake.gets if p == "/api/v1/spool"]


# ---------------------------------------------------------------------------
# GET /api/spools_by_filament: the filament window, Delete's and Merge's counts
# ---------------------------------------------------------------------------

def test_the_spool_list_route_lists_only_the_filaments_spools(client, wire):
    """By `filament.id`: through the old alias, a Spoolman that no longer knows it
    answered every spool, and the window listed other filaments' spools."""
    wire(_fake())
    assert [s["id"] for s in client.get("/api/spools_by_filament?id=12").get_json()] == [57]
    both = client.get("/api/spools_by_filament?id=12&allow_archived=true").get_json()
    assert sorted(s["id"] for s in both) == [57, 58]


@pytest.mark.parametrize("how", ["list_reads_fail", "down"])
def test_the_spool_list_route_says_it_couldnt_read(client, wire, how):
    fake, _logged = wire(_fake())
    setattr(fake, how, True)
    r = client.get("/api/spools_by_filament?id=12&allow_archived=true")
    assert r.status_code == 502
    body = r.get_json()
    assert body["read_ok"] is False
    assert body["error"].startswith("Couldn't read filament #12's spools: "), body
    assert "spoolman.test" not in body["error"]          # no address in front of a person


def test_the_spool_list_route_refuses_another_filaments_spool(client, wire):
    """A Spoolman that ignores the filter answers every spool: refused, never shown."""
    wire(_fake(filters=()))
    r = client.get("/api/spools_by_filament?id=12")
    assert r.status_code == 502
    assert r.get_json()["error"] == ("Couldn't read filament #12's spools: Spoolman listed spool #70 "
                                     "under filament #12, but it belongs to filament #13.")


def test_the_spool_list_route_wants_a_filament(client, wire):
    wire(_fake())
    assert client.get("/api/spools_by_filament").status_code == 400
    r = client.get("/api/spools_by_filament?id=abc")
    assert r.status_code == 400 and r.get_json()["read_ok"] is False


# ---------------------------------------------------------------------------
# DELETE /api/filament/<fid>: Delete this filament…
# ---------------------------------------------------------------------------

def test_delete_this_filament_deletes_its_archived_spools_too(client, wire):
    """C4: the warning has always counted them; left in place they kept the
    filament from being deleted (Spoolman refuses while a spool names it)."""
    fake, logged = wire(_fake())
    r = client.delete("/api/filament/12")
    assert r.status_code == 200, r.get_json()
    assert r.get_json() == {"success": True, "deleted_filament_id": 12, "deleted_spool_ids": [57, 58]}
    assert set(fake.records["spool"]) == {70} and set(fake.records["filament"]) == {13}
    [line] = [m for m, _lv in logged if "Deleted Filament" in m]
    assert "cascade: 2 child spool(s), 1 of them archived" in line, line


@pytest.mark.parametrize("how", ["list_reads_fail", "down"])
def test_delete_this_filament_deletes_nothing_when_it_couldnt_list_the_spools(client, wire, how):
    fake, logged = wire(_fake())
    setattr(fake, how, True)
    r = client.delete("/api/filament/12")
    assert r.status_code == 502
    assert fake.delete_log == [], "nothing may be deleted before FCC has read the list"
    assert set(fake.records["spool"]) == {57, 58, 70} and set(fake.records["filament"]) == {12, 13}
    error = r.get_json()["error"]
    assert "nothing was deleted" in error.lower(), error
    assert "spoolman.test" not in error
    assert any(lv == "WARNING" for _m, lv in logged), logged


def test_delete_this_filament_answers_no_such_filament_before_any_delete(client, wire):
    fake, _logged = wire(_fake())
    r = client.delete("/api/filament/99")
    assert r.status_code == 404
    assert r.get_json() == {"success": False, "error": "There is no filament #99 in Spoolman."}
    assert fake.delete_log == []


def test_delete_this_filament_deletes_nothing_when_it_couldnt_read_the_filament(client, wire):
    fake, _logged = wire(_fake())
    fake.script("GET", "/api/v1/filament/12", (500, {"message": "database is locked"}))
    r = client.delete("/api/filament/12")
    assert r.status_code == 502
    assert r.get_json()["error"] == ("Couldn't read filament #12 from Spoolman, so nothing was deleted. "
                                     "Try again in a moment.")
    assert fake.delete_log == []


def test_delete_this_filament_refuses_a_list_holding_another_filaments_spool(client, wire):
    """A Spoolman that ignores the filter: deleting what it listed would have
    deleted filament 13's spool."""
    fake, _logged = wire(_fake(filters=()))
    r = client.delete("/api/filament/12")
    assert r.status_code == 502
    assert fake.delete_log == []
    assert "belongs to filament #13" in r.get_json()["error"]


def test_delete_this_filament_names_the_filament_escaped(client, wire):
    fake, logged = wire(_fake())
    fake.records["filament"][12]["name"] = "Robin's <Egg> & Blue"
    r = client.delete("/api/filament/12")
    assert r.status_code == 200
    [line] = [m for m, _lv in logged if "Deleted Filament" in m]
    assert "Robin's &lt;Egg&gt; &amp; Blue" in line and "<Egg>" not in line, line


# ---------------------------------------------------------------------------
# POST /api/backfill_spool_weights/<fid>
# ---------------------------------------------------------------------------

def test_the_backfill_writes_only_the_filaments_spools(client, wire):
    """Through the old alias, a Spoolman that no longer knows it answered every
    spool, and the backfill wrote this filament's empty weight onto all of them."""
    fake, _logged = wire(_fake())
    r = client.post("/api/backfill_spool_weights/12")
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["updated_ids"] == [57, 58]
    assert sorted({eid for ent, eid, _b in fake.patches if ent == "spool"}) == [57, 58]
    assert "spool_weight" not in fake.records["spool"][70]


@pytest.mark.parametrize("how", ["list_reads_fail", "listed_another"])
def test_the_backfill_writes_nothing_when_it_couldnt_read_the_list(client, wire, how):
    fake, _logged = wire(_fake(filters=() if how == "listed_another" else ("filament.id",)))
    fake.list_reads_fail = how == "list_reads_fail"
    r = client.post("/api/backfill_spool_weights/12")
    assert r.status_code == 502
    assert r.get_json()["msg"].startswith("Couldn't list filament #12's spools: "), r.get_json()
    assert fake.patches == []


# ---------------------------------------------------------------------------
# POST /api/filament/<fid>/flag_spool_labels: a label field changed
# ---------------------------------------------------------------------------

def test_the_label_flag_flags_the_filaments_spools_in_stock(client, wire):
    fake, _logged = wire(_fake())
    fake.fields["spool"] = [{"key": "needs_label_print", "field_type": "boolean", "name": "x"},
                            {"key": "product_url", "field_type": "text", "name": "y"}]
    r = client.post("/api/filament/12/flag_spool_labels")
    assert r.get_json()["success"] is True and r.get_json()["flagged"] == [57]
    assert {eid for ent, eid, _b in fake.patches if ent == "spool"} == {57}


def test_a_spool_the_label_flag_couldnt_mark_is_said_in_words(client, wire):
    """The review of Group 67 (A5). RED on ae9e6595: the raw text alone."""
    fake, _logged = wire(_fake())
    fake.fields["spool"] = [{"key": "needs_label_print", "field_type": "boolean", "name": "x"},
                            {"key": "product_url", "field_type": "text", "name": "y"}]
    fake.script("PATCH", "/api/v1/spool/57", (500, {"message": "database is locked"}))
    [err] = client.post("/api/filament/12/flag_spool_labels").get_json()["errors"]
    assert (err["id"], err["words"], err["may_have_saved"]) == (
        57, "Spoolman refused it: database is locked.", False), err
    assert err["error"].startswith("HTTP 500"), "the raw text stays"


def test_a_mark_whose_answer_was_lost_may_have_landed(client, wire):
    """The review of Group 67 (A5). RED on ae9e6595: no `may_have_saved`."""
    fake, _logged = wire(_fake())
    fake.fields["spool"] = [{"key": "needs_label_print", "field_type": "boolean", "name": "x"},
                            {"key": "product_url", "field_type": "text", "name": "y"}]
    fake.lose_answer[("PATCH", "/api/v1/spool/57")] = requests.exceptions.ReadTimeout("Read timed out.")
    [err] = client.post("/api/filament/12/flag_spool_labels").get_json()["errors"]
    assert (err["id"], err["may_have_saved"]) == (57, True), err
    assert err["words"] == "Spoolman didn't answer in time.", err


@pytest.mark.parametrize("how", ["list_reads_fail", "down"])
def test_the_label_flag_says_it_couldnt_list_the_spools(client, wire, how):
    """It answered success with nothing flagged, and the page dropped the failure:
    the reprint reminders were lost unseen."""
    fake, logged = wire(_fake())
    setattr(fake, how, True)
    body = client.post("/api/filament/12/flag_spool_labels").get_json()
    assert body["success"] is False and body["flagged"] == []
    assert body["msg"].startswith("Filament #12 was saved, but FCC couldn't list its spools"), body
    assert fake.patches == []
    [line] = [m for m, lv in logged if lv == "WARNING"]
    assert "couldn't list its spools" in line, line


# ---------------------------------------------------------------------------
# The Prusament spool QR scan
# ---------------------------------------------------------------------------

def _parsed():
    return [{"name": "Prusament PLA Galaxy Black", "material": "PLA", "vendor": {"name": "Prusament"},
             "settings_extruder_temp": 215, "settings_bed_temp": 60,
             "extra": {"nozzle_temp_max": "230", "bed_temp_max": "65"}}]


def _scan(client):
    return client.post("/api/identify_scan", json={"text": URL, "source": "barcode"}).get_json()


def test_a_prusament_scan_offers_nothing_when_it_couldnt_list_the_filaments_spools(client, wire):
    """Its temps differ from the filament's; whether to offer them hangs on the
    filament having no spool in stock. A list it couldn't read read as "none in
    use", and the scan offered to overwrite the temps of a filament in use."""
    fake, logged = wire(_fake())
    everything = [dict(rec) for rec in fake.records["spool"].values()]
    fake.script("GET", "/api/v1/spool",
                (200, everything),                           # the scan's match: #57 holds the QR
                (503, {"message": "unavailable (test)"}))    # the filament's spools
    with patch("external_parsers.search_external", return_value=_parsed()), \
         patch("spoolman_api.update_spool", return_value={"id": 57}):
        res = _scan(client)
    assert res["type"] == "prusament_matched", res
    assert res["conflicts"] == [], "nothing may be offered over a filament FCC couldn't check"
    assert any("couldn't list its spools" in m and "not prompting" in m for m, _lv in logged), logged


def test_a_prusament_scan_still_offers_the_temps_of_a_filament_with_no_spool_in_stock(client, wire):
    fake, _logged = wire(_fake())
    fake.records["spool"][57]["archived"] = True
    with patch("external_parsers.search_external", return_value=_parsed()), \
         patch("spoolman_api.update_spool", return_value={"id": 57}):
        res = _scan(client)
    assert res["type"] == "prusament_matched", res
    assert {c["field"] for c in res["conflicts"]} >= {"settings_extruder_temp", "settings_bed_temp"}, res


@pytest.mark.parametrize("how", ["list_reads_fail", "down"])
def test_a_prusament_scan_never_reads_a_list_it_couldnt_read_as_not_owned(client, wire, how):
    """With Spoolman not answering, scanning the QR of a spool already owned said it
    "isn't in inventory yet" and opened the Add wizard to onboard it a second time."""
    fake, logged = wire(_fake())
    setattr(fake, how, True)
    with patch("external_parsers.search_external", return_value=_parsed()) as page:
        res = _scan(client)
    assert res["type"] == "error", res
    assert res["msg"] == ("FCC couldn't read the spool list from Spoolman, so it couldn't tell whether this "
                          "Prusament spool is in inventory. Scan it again in a moment.")
    assert not page.called
    assert any(lv == "WARNING" and "couldn't read the spool list" in m for m, lv in logged), logged
    assert not any("isn't in inventory yet" in m for m, _lv in logged)


# ---------------------------------------------------------------------------
# Nothing reads a filament's spools by the deprecated alias any more
# ---------------------------------------------------------------------------

def test_no_backend_module_reads_spools_by_the_deprecated_alias():
    """Spoolman answers every spool to a query name it doesn't know, so a read by
    the `filament_id` alias lists other filaments' spools the day it goes."""
    import source_family
    text = source_family.read_app_family()
    assert "spool?filament_id=" not in text
    assert "get_spools_for_filament" not in text
