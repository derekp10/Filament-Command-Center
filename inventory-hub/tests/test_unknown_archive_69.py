"""Group 69.1: write off lost spools from the Unknown list, as used up.

An audit's Done parks the spools it didn't find at ❓ Unknown. A spool that is
really gone took a visit to its own window to archive. Now the Unknown view's
📦 Archive lost spools… ticks the ones that are gone and writes them off in one
question (POST /api/unknown/archive, logic.archive_lost_spools).

Derek, 2026-12-09, asked whether they should keep their grams: "Set them to 0g.
Currently Archive is meant for spools that are used up, and it's there for
reference/historical data. putting spools in there with a filament amount on
them will look like a bug if I see it later." So each one's used weight goes to
its total, which archives it, and it stays at Unknown with its audit's note.
Weighing it brings it back, at Unknown.

Only a spool still lost is written: read right before its write, its own
location Unknown, not archived, not in the scan buffer, with a known total.
Anything else is left alone and named. The real route and the real
update_spool on tests/spoolman_extra_fake.SpoolmanHTTPFake (the `env` fixture
of test_audit_session_58.py). Hermetic: runs under --offline.
"""
from __future__ import annotations

import json

import pytest
import requests

import logic
import spoolman_api
import state
import weigh_stamps
from test_audit_session_58 import env, log_text, scan  # noqa: F401 (env: the fixture)

NOTE = "LR-MDB-1:2@2026-12-01"
# requests' own words for a read that timed out (refusal_words reads them as such).
TIMED_OUT = "HTTPConnectionPool(host='spoolman.test', port=7000): Read timed out. (read timeout=15)"


def lost(env, sid, left=600.0, location="UNKNOWN", archived=False, total=1000.0, net=1000.0, **extra):
    """A spool an audit parked at Unknown (its note), with `left` grams of `total`."""
    extra.setdefault("fcc_pre_audit_location", NOTE)
    rec = {"location": location, "archived": archived,
           "filament": {"id": sid + 1000, "name": "Galaxy Black", "material": "PLA", "color_hex": "222222",
                        "vendor": {"id": 1, "name": "Some Brand"}, "extra": {}, "weight": net}}
    if total is not None:
        rec.update(initial_weight=total, used_weight=total - left, remaining_weight=left)
    elif net is not None:
        rec.update(used_weight=net - left, remaining_weight=left)
    return env["fake"].add("spool", sid, {k: json.dumps(v) for k, v in extra.items()}, **rec)


def write_off(env, ids):
    res = env["client"].post("/api/unknown/archive", json={"ids": ids})
    assert res.status_code == 200, res.get_data(as_text=True)
    return res.get_json()


def rec(env, sid):
    return env["fake"].records["spool"][sid]


def note_of(env, sid, key="fcc_pre_audit_location"):
    raw = (rec(env, sid).get("extra") or {}).get(key)
    return None if raw is None else json.loads(raw)


def patched(env):
    return [(eid, body) for entity, eid, body in env["fake"].patches if entity == "spool"]


# --- the write-off -----------------------------------------------------------------------

def test_a_ticked_lost_spool_is_written_off_at_unknown_with_its_note(env, monkeypatch):
    noted = []
    monkeypatch.setattr(weigh_stamps, "note_own_change", lambda sid, g, at=None: noted.append((sid, g)))
    lost(env, 57, left=600.0)
    body = write_off(env, [57])
    assert body == {"success": True, "archived": [{"id": 57, "grams": 600.0}], "stayed": [], "failed": [],
                    "msg": "Archived #57 at ❓ Unknown as used up: weigh it to bring it back."}, body
    r = rec(env, 57)
    assert r["archived"] is True and r["location"] == "UNKNOWN"
    assert r["used_weight"] == 1000.0 and r["remaining_weight"] == 0
    assert note_of(env, 57) == NOTE                                   # its audit's note kept
    assert patched(env) == [(57, {"used_weight": 1000.0, "archived": True, "location": "UNKNOWN"})]
    assert noted == [(57, 600.0)]                                     # FCC's own change, not a weighing
    lines = log_text(env)
    assert "📦 Auto-archived Spool #57 (remaining weight hit 0) — still at UNKNOWN" in lines, lines
    assert lines[-1] == ("📦 Archived 1 lost spool at ❓ Unknown as used up (0 g left): #57 (600 g). "
                         "Weigh it to bring it back."), lines
    assert [c for m, c, _ in env["logs"] if m == lines[-1]] == ["INFO"]


def test_several_spools_are_named_with_the_grams_each_had(env):
    for sid, left in ((57, 600.0), (58, 12.4), (60, 230.0), (61, 99.6)):
        lost(env, sid, left=left)
    body = write_off(env, [57, 58, 60, 61])
    assert [a["id"] for a in body["archived"]] == [57, 58, 60, 61]
    assert body["msg"] == "Archived 4 spools at ❓ Unknown as used up: weigh one to bring it back."
    assert log_text(env)[-1] == ("📦 Archived 4 lost spools at ❓ Unknown as used up (0 g left): #57 (600 g), "
                                 "#58 (12 g), #60 (230 g) and #61 (100 g). Weigh one to bring it back.")


def test_an_inherited_total_is_written_off_too(env):
    """A spool with no total of its own takes its filament's net weight as its total,
    as the archive edge and Spoolman do."""
    lost(env, 57, left=300.0, total=None, net=750.0)
    body = write_off(env, [57])
    assert body["success"] and body["archived"] == [{"id": 57, "grams": 300.0}]
    assert rec(env, 57)["archived"] is True and rec(env, 57)["used_weight"] == 750.0


def test_an_older_pre_archive_note_goes_so_a_weigh_brings_it_back_at_unknown(env):
    """A note from an earlier archive would send a refilled spool back there (63.1):
    the write-off clears it, and a weigh brings the spool back at Unknown,
    its audit's note kept."""
    lost(env, 57, left=600.0, fcc_pre_archive_location="SHELF-1")
    assert write_off(env, [57])["success"]
    assert note_of(env, 57, "fcc_pre_archive_location") == ""
    assert patched(env)[-1][1]["extra"]["fcc_pre_archive_location"] == '""'   # in Spoolman's wire form
    res = env["client"].post("/api/spool/update", json={"id": 57, "updates": {"used_weight": 400.0}})
    assert res.get_json()["status"] == "success", res.get_json()
    r = rec(env, 57)
    assert r["archived"] is False and r["location"] == "UNKNOWN"
    assert note_of(env, 57) == NOTE


def test_spools_that_arent_lost_any_more_are_left_alone_and_named(env, monkeypatch):
    lost(env, 58, location="SHELF-1")                                 # turned up
    lost(env, 59)                                                     # in the scan buffer
    lost(env, 60, archived=True)                                      # archived already
    lost(env, 62, total=None, net=None)                               # no total on record
    lost(env, 63, location="")                                        # turned up, Unassigned
    monkeypatch.setattr(state, "GLOBAL_BUFFER", [{"id": 59, "display": "Galaxy Black"}])
    body = write_off(env, [58, 59, 60, 61, 62, 63])                   # #61 isn't in Spoolman
    assert body["success"] is True and body["archived"] == [] and body["failed"] == []
    assert body["stayed"] == [
        {"id": 58, "why": "now at SHELF-1"},
        {"id": 59, "why": "in the scan buffer"},
        {"id": 60, "why": "archived already"},
        {"id": 61, "why": "no longer in Spoolman"},
        {"id": 62, "why": "no total on record to set to 0 g (archive it in its own window)"},
        {"id": 63, "why": "now Unassigned"},
    ], body["stayed"]
    assert patched(env) == []
    assert body["msg"] == (
        "Left #58 alone: now at SHELF-1. Left #59 alone: in the scan buffer. Left #60 alone: archived already. "
        "Left #61 alone: no longer in Spoolman. Left #62 alone: no total on record to set to 0 g (archive it in "
        "its own window). Left #63 alone: now Unassigned.")
    assert log_text(env)[-1].startswith("📦 Nothing was archived at ❓ Unknown. Left #58 alone: now at SHELF-1.")
    assert [c for m, c, _ in env["logs"] if m == log_text(env)[-1]] == ["WARNING"]


def test_a_reason_shared_by_several_spools_is_said_once(env, monkeypatch):
    for sid in (57, 58, 59):
        lost(env, sid)
    monkeypatch.setattr(state, "GLOBAL_BUFFER", [{"id": 57}, {"id": 59}])
    body = write_off(env, [57, 58, 59])
    # PIN UPDATED DELIBERATELY (the check of Group 69's review fixes, W3): the weigh
    # sentence came last, so its "it" read as #59, a spool left alone.
    assert body["msg"] == ("Archived #58 at ❓ Unknown as used up: weigh it to bring it back. "
                           "Left #57 and #59 alone: in the scan buffer.")


def test_a_loaded_spool_with_an_old_unknown_trail_is_never_written(env):
    lost(env, 57, location="XL-1", physical_source="UNKNOWN")
    body = write_off(env, [57])
    assert body["stayed"] == [{"id": 57, "why": "now at XL-1"}] and patched(env) == []


def test_ids_are_taken_once_each_in_order(env):
    for sid in (57, 58):
        lost(env, sid)
    body = write_off(env, ["58", 57, 58, True, "x", 57.0])
    assert [a["id"] for a in body["archived"]] == [58, 57]
    assert [eid for eid, _b in patched(env)] == [58, 57]


# --- reads and writes that fail ---------------------------------------------------------

def test_an_unreadable_spool_writes_nothing_and_an_outage_costs_two_reads(env):
    for sid in (57, 58, 59, 60):
        lost(env, sid)
    env["fake"].down = True
    env["fake"].gets.clear()
    body = write_off(env, [57, 58, 59, 60])
    assert body["success"] is False and body["archived"] == []
    assert body["failed"] == [{"id": sid, "why": "couldn't be read from Spoolman"} for sid in (57, 58, 59, 60)]
    assert patched(env) == []
    assert len([g for g in env["fake"].gets if g.startswith("/api/v1/spool/")]) == 2, env["fake"].gets
    assert body["msg"] == "Couldn't archive 4 spools (couldn't be read from Spoolman)."


def _reads_answer(env, monkeypatch, status=None, silent=()):
    """Spoolman answers these spools' own reads with `status` (a broken record), or
    not at all (`silent`); every other read as it is."""
    import re
    from spoolman_extra_fake import _Resp
    real_get = env["fake"].get

    def get(url, timeout=None, **kw):
        m = re.search(r"/api/v1/spool/(\d+)$", str(url).rstrip("/"))
        if m and int(m.group(1)) in silent:
            raise requests.exceptions.ReadTimeout(TIMED_OUT)
        if m and status and int(m.group(1)) in (58, 59):
            return _Resp(status, {"message": "database is locked (test)"})
        return real_get(url, timeout=timeout, **kw)

    monkeypatch.setattr(spoolman_api.requests, "get", get)


def test_a_5xx_answer_never_stops_the_reads(env, monkeypatch):
    """Group 69's review, E2: an answer, a broken record's too, starts 69.3's count
    again, so the spools after two such reads are still read and written off."""
    for sid in range(57, 63):
        lost(env, sid)
    _reads_answer(env, monkeypatch, status=500)
    body = write_off(env, list(range(57, 63)))
    assert [a["id"] for a in body["archived"]] == [57, 60, 61, 62], body
    assert [f["id"] for f in body["failed"]] == [58, 59], body


def test_one_unanswered_read_between_answers_never_stops_the_reads(env, monkeypatch):
    for sid in range(57, 63):
        lost(env, sid)
    _reads_answer(env, monkeypatch, silent=(58, 60))
    body = write_off(env, list(range(57, 63)))
    assert [a["id"] for a in body["archived"]] == [57, 59, 61, 62], body
    assert [f["id"] for f in body["failed"]] == [58, 60], body


def test_a_write_whose_answer_was_lost_but_landed_counts(env):
    lost(env, 57)
    env["fake"].lose_answer[("PATCH", "/api/v1/spool/57")] = requests.exceptions.ReadTimeout(TIMED_OUT)
    body = write_off(env, [57])
    assert body["success"] is True and body["archived"] == [{"id": 57, "grams": 600.0}], body
    assert rec(env, 57)["archived"] is True and rec(env, 57)["location"] == "UNKNOWN"
    assert not [m for m in log_text(env) if m.startswith("❌")], log_text(env)


def test_a_write_whose_answer_was_lost_and_couldnt_be_read_back_is_said_as_such(env, monkeypatch):
    lost(env, 57)
    fake = env["fake"]
    fake.lose_answer[("PATCH", "/api/v1/spool/57")] = requests.exceptions.ReadTimeout(TIMED_OUT)
    real_patch = fake.patch

    def patch_then_down(url, json=None, timeout=None, **kw):  # noqa: A002 (requests' kwarg)
        try:
            return real_patch(url, json=json, timeout=timeout, **kw)
        except Exception:
            fake.down = True        # and its read-back gets no answer either
            raise
    monkeypatch.setattr(spoolman_api.requests, "patch", patch_then_down)
    body = write_off(env, [57])
    assert body["success"] is False and body["archived"] == []
    assert body["failed"] == [{"id": 57, "why": "Spoolman didn't answer in time", "unsure": True}], body
    assert body["msg"] == ("FCC couldn't tell whether #57 was archived (Spoolman didn't answer in time): "
                           "look in the Unknown list.")
    # The Activity Log says the same (the review of Group 69, D2): a write that may have
    # landed is never an ERROR "Couldn't archive", and its summary never opens "Nothing
    # was archived". Its raw text goes on a WARNING line saying FCC couldn't tell.
    lines = [(m, c) for m, c, _ in env["logs"]]
    assert not [m for m, c in lines if c == "ERROR" or m.startswith("\u274c")], lines
    warned = [m for m, c in lines if c == "WARNING" and m.startswith(
        "\u26a0\ufe0f FCC couldn't tell whether lost #57 was archived at Unknown: ")]
    assert len(warned) == 1 and "Read timed out" in warned[0], lines
    assert log_text(env)[-1] == ("\U0001f4e6 FCC couldn't tell whether #57 was archived (Spoolman didn't "
                                 "answer in time): look in the Unknown list."), log_text(env)
    assert "Nothing was archived" not in " ".join(log_text(env))


def test_a_refused_write_gets_one_escaped_error_line_for_its_reason(env):
    for sid in (57, 58):
        lost(env, sid)
        env["fake"].script("PATCH", f"/api/v1/spool/{sid}", (500, {"message": "database <b>locked</b>"}))
    body = write_off(env, [57, 58])
    assert body["success"] is False and body["archived"] == []
    assert body["failed"] == [{"id": sid, "why": "Spoolman refused it: database <b>locked</b>"} for sid in (57, 58)]
    errors = [m for m, c, _ in env["logs"] if c == "ERROR"]
    assert errors == ['❌ Couldn\'t archive lost #57 and #58 at Unknown: HTTP 500: {&quot;message&quot;: '
                      '&quot;database &lt;b&gt;locked&lt;/b&gt;&quot;}'] or errors == [
        '❌ Couldn\'t archive lost #57 and #58 at Unknown: HTTP 500: {"message": "database &lt;b&gt;locked&lt;/b&gt;"}'], errors
    assert "<b>" not in log_text(env)[-1] and "&lt;b&gt;locked" in log_text(env)[-1]
    assert body["msg"] == "Couldn't archive #57 and #58 (Spoolman refused it: database <b>locked</b>)."


def test_a_written_off_spool_that_turns_up_is_told_to_weigh_it_first(env):
    """The review of Group 69, D1: a written-off spool's label scanned when it turns up
    said "Scan where it goes", and a place's label then filed it there still archived at
    0 g, out of that place's list and out of stock. It says to weigh it first."""
    lost(env, 57)
    write_off(env, [57])
    env["logs"].clear()
    ans = scan(env, "ID:57", source="keyboard")
    words = ("#57 turned up. It was marked lost by the audit of LR-MDB-1 slot 2 on 2026-12-01, then archived. "
             "Weigh it first to bring it back, then scan where it goes.")
    assert ans["lost_msg"] == words, ans.get("lost_msg")
    assert (f"\u2753 {words}", "WARNING", "ffaa00") in env["logs"], env["logs"]


def test_the_summary_line_escapes_a_place(env):
    lost(env, 58, location="<b>SHELF</b>")
    write_off(env, [58])
    assert log_text(env)[-1] == ("📦 Nothing was archived at ❓ Unknown. Left #58 alone: now at "
                                 "&lt;b&gt;SHELF&lt;/b&gt;.")


# --- the route's refusals ---------------------------------------------------------------

@pytest.mark.parametrize("payload", [{}, {"ids": []}, {"ids": "57"}, None, [57]])
def test_no_ids_is_refused_before_anything_is_read(env, payload):
    env["fake"].gets.clear()
    res = env["client"].post("/api/unknown/archive", json=payload)
    assert res.status_code == 400
    assert res.get_json() == {"success": False, "msg": "No spools were named, so nothing was archived."}
    assert env["fake"].gets == [] and patched(env) == []


def test_it_is_refused_during_an_audit_and_an_armed_bulk_move(env, monkeypatch):
    lost(env, 57)
    env["fake"].gets.clear()
    monkeypatch.setitem(state.AUDIT_SESSION, "active", True)
    body = write_off(env, [57])
    assert body == {"success": False, "msg": "Archiving lost spools is off while an audit is running. "
                                             "Finish or cancel the audit first."}
    monkeypatch.setitem(state.AUDIT_SESSION, "active", False)
    monkeypatch.setitem(state.BULK_MOVE_SESSION, "active", True)
    body = write_off(env, [57])
    assert body == {"success": False, "msg": "Archiving lost spools is off while a bulk move is armed. "
                                             "Commit or cancel the bulk move first."}
    assert env["fake"].gets == [] and patched(env) == []
    assert rec(env, 57)["archived"] is False


def test_the_route_is_logics_and_apps():
    import app as app_module
    import routes_locations
    assert app_module.api_unknown_archive is routes_locations.api_unknown_archive
    assert logic.UNKNOWN_ARCHIVE_NONE_MSG == "No spools were named, so nothing was archived."


# --- the check of the review's fixes (W1 to W3) ----------------------------------------------

def test_the_weigh_sentence_goes_with_the_spools_archived(env):
    """W3: it came last, so its "it" read as the spool named just before it, here one left
    alone, in stock on a shelf."""
    lost(env, 57)
    lost(env, 60, location="SHELF-1")
    body = write_off(env, [57, 60])
    assert body["msg"] == ("Archived #57 at ❓ Unknown as used up: weigh it to bring it back. "
                           "Left #60 alone: now at SHELF-1.")
    assert log_text(env)[-1] == ("📦 Archived 1 lost spool at ❓ Unknown as used up (0 g left): #57 (600 g). "
                                 "Weigh it to bring it back. Left #60 alone: now at SHELF-1.")


def test_a_spool_put_at_unknown_by_hand_and_written_off_is_told_to_weigh_it_first(env):
    """W1: with no audit's note its scan said nothing, and a place's label filed it there
    still archived at 0 g."""
    lost(env, 57, fcc_pre_audit_location="")
    write_off(env, [57])
    env["logs"].clear()
    ans = scan(env, "ID:57", source="keyboard")
    words = ("#57 turned up. It was archived at ❓ Unknown. "
             "Weigh it first to bring it back, then scan where it goes.")
    assert ans["lost_msg"] == words, ans.get("lost_msg")
    assert "lost_from" not in ans
    assert (f"\u2753 {words}", "WARNING", "ffaa00") in env["logs"], env["logs"]


def test_a_spool_in_stock_at_unknown_with_no_note_says_nothing(env):
    """A pin: one put at Unknown by hand and still in stock is lost by nobody."""
    lost(env, 57, fcc_pre_audit_location="")
    ans = scan(env, "ID:57", source="keyboard")
    assert "lost_msg" not in ans


def _move(env, target, ids):
    res = env["client"].post("/api/smart_move", json={
        "location": target, "spools": ids, "confirmed_toolheads": [], "confirmed_fed_heads": []})
    assert res.status_code == 200, res.get_data(as_text=True)
    return res.get_json()


def test_a_written_off_spool_filed_on_a_shelf_is_said_to_stay_archived(env):
    """W2: after the scan's words, a place's label still filed it there archived at 0 g,
    out of that place's list and out of stock, and the move said only "#57 … -> SHELF-1"."""
    lost(env, 57)
    write_off(env, [57])
    env["logs"].clear()
    body = _move(env, "SHELF-1", [57])
    assert body["status"] == "success" and body["still_archived"] == [{"id": 57, "place": "SHELF-1"}], body
    assert rec(env, 57)["archived"] is True and rec(env, 57)["location"] == "SHELF-1"
    said = ("📦 #57 is archived: it is filed in SHELF-1 but stays archived, out of SHELF-1's list and out of "
            "stock. Weigh it to bring it back.")
    assert (said, "WARNING", "ffaa00") in env["logs"], env["logs"]


def test_a_written_off_spool_filed_in_a_box_is_said_to_stay_archived(env):
    """W2, the dryer branch."""
    lost(env, 57)
    write_off(env, [57])
    body = _move(env, "LR-MDB-1", [57])
    assert body["status"] == "success" and body["still_archived"] == [{"id": 57, "place": "LR-MDB-1"}], body
    assert rec(env, 57)["archived"] is True and rec(env, 57)["location"] == "LR-MDB-1"


def test_an_archived_spool_put_away_from_anywhere_else_says_nothing_more(env):
    """A pin: an empty spool archived off its place and put away is no find."""
    lost(env, 57, location="", archived=True, left=0.0)
    body = _move(env, "SHELF-1", [57])
    assert body["status"] == "success" and "still_archived" not in body, body
    assert not [m for m in log_text(env) if "stays archived" in m]


def test_a_spool_in_stock_moved_out_of_unknown_says_nothing_more(env):
    """A pin: a lost spool that turned up in stock is filed as any spool is."""
    lost(env, 57)
    body = _move(env, "SHELF-1", [57])
    assert body["status"] == "success" and "still_archived" not in body, body
