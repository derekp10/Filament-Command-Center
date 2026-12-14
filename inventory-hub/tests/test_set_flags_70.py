"""Group 70.4 (f): a label flagged already writes nothing, and the doors that queue many
labels flag them in one request, on the real write functions over SpoolmanHTTPFake.

Before, every queue add posted /api/print_queue/set_flag, which read the label's record
and wrote its flag whatever it held: a read and a write each (about three Spoolman
requests a label, with update_spool's own read before it merges). So the Backlog's
Queue Selected re-wrote the flag of every row, each up already, and Find Multi-Spool's
Add All sent one request per spool. Now set_flag writes nothing for a flag that is up,
and /api/print_queue/set_flags takes them all at once: one list read for the spools, a
write only where the flag is down (the flag alone, merged into the record's extras), a
write whose answer was lost read back, and what it couldn't do said in words, in its
answer and in one Activity Log line. RED on b9d62439: set_flag wrote every time, and
the bulk route didn't exist.
"""
from __future__ import annotations

import app as app_module
import spoolman_api
from test_audit_no_label_58 import refuse_writes
from test_audit_session_58 import add_spool, env  # noqa: F401  (env: the fixture)
from test_label_scan_says_69_6a import _lose, _lose_and_go_quiet, add_filament, lines, wire

TAIL = " Their labels are in the print queue all the same."


def _post(path, body, status=200):
    res = app_module.app.test_client().post(path, json=body)
    assert res.status_code == status, res.get_data(as_text=True)
    return res.get_json()


def _flags(items, status=200):
    return _post("/api/print_queue/set_flags", {"items": items}, status)


def _patched(env):
    return [(entity, eid) for entity, eid, _body in env["fake"].patches]


# --- set_flag: a flag up already ------------------------------------------------------------

def test_set_flag_writes_nothing_for_a_spools_flag_up_already(env):
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    assert _post("/api/print_queue/set_flag", {"id": 57, "type": "spool"}) == {"success": True, "already": True}
    assert env["fake"].patches == []


def test_set_flag_writes_nothing_for_a_filaments_flag_up_already(env):
    add_filament(env, 12, needs_label_print=True)
    assert _post("/api/print_queue/set_flag", {"id": 12, "type": "filament"}) == {"success": True, "already": True}
    assert env["fake"].patches == []


def test_flag_again_on_a_flag_up_already_says_so_with_no_log_line(env):
    add_spool(env, 57, "LR-MDB-1", needs_label_print=True)
    answer = _post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    assert answer == {"success": True, "already": True,
                      "msg": "Spool #57 is flagged for a new label already, so it is in the 🏷️ Label Backlog."}
    assert env["fake"].patches == [] and lines(env, "Spool #57") == []


def test_flag_again_on_an_archived_spools_flag_up_already_says_the_backlog_wont_list_it(env):
    """Guard (green on a8bec395 too): the review of Group 70, r5-2 found this state
    untested. The Backlog doesn't list an archived spool, so its words never promise it
    does; nothing is written and no line is logged."""
    add_spool(env, 57, "", needs_label_print=True)
    env["fake"].records["spool"][57]["archived"] = True
    answer = _post("/api/print_queue/set_flag", {"id": 57, "type": "spool", "say": True})
    assert answer == {"success": True, "already": True,
                      "msg": "Spool #57 is flagged for a new label already, but it is archived, so the 🏷️ Label "
                             "Backlog doesn't list it: it shows there once the spool is back in stock."}
    assert env["fake"].patches == [] and lines(env, "Spool #57") == []


def test_set_flag_still_writes_a_flag_that_is_down(env):
    add_spool(env, 58, "LR-MDB-1", needs_label_print=False)
    assert _post("/api/print_queue/set_flag", {"id": 58, "type": "spool"}) == {"success": True}
    assert _patched(env) == [("spool", 58)] and wire(env, "spool", 58) == "true"


# --- set_flags: many at once ------------------------------------------------------------------

def test_set_flags_reads_the_spools_once_and_writes_only_the_flags_that_are_down(env):
    add_spool(env, 1, "LR-MDB-1", needs_label_print=True)
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False, container_slot="2")
    add_spool(env, 3, "LR-MDB-1", container_slot="3")                 # no label status yet
    env["fake"].records["spool"][3]["archived"] = True
    add_filament(env, 12, needs_label_print=False)
    add_filament(env, 13, needs_label_print=True)
    answer = _flags([{"id": 1, "type": "spool"}, {"id": 2, "type": "spool"}, {"id": 3, "type": "spool"},
                     {"id": 12, "type": "filament"}, {"id": 13, "type": "filament"}])
    assert answer == {"success": True, "failed": [],
                      "flagged": [{"id": 2, "type": "spool"}, {"id": 3, "type": "spool"},
                                  {"id": 12, "type": "filament"}],
                      "already": [{"id": 1, "type": "spool"}, {"id": 13, "type": "filament"}]}
    assert _patched(env) == [("spool", 2), ("spool", 3), ("filament", 12)]
    for entity, eid in (("spool", 2), ("spool", 3), ("filament", 12)):
        assert wire(env, entity, eid) == "true"
    # The flag alone, merged: each spool keeps its other extras.
    assert env["fake"].extra("spool", 2)["container_slot"] == '"2"'
    assert env["fake"].extra("spool", 3)["container_slot"] == '"3"'
    gets = env["fake"].gets
    assert gets.count("/api/v1/spool") == 1, gets                 # one list read, archived ones in it
    assert "/api/v1/spool/1" not in gets, gets                     # a flag up already: no read of its own
    assert env["logs"] == []


def test_a_spool_no_longer_in_spoolman_is_said_and_the_rest_are_flagged(env):
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False)
    answer = _flags([{"id": 2, "type": "spool"}, {"id": 404, "type": "spool"}])
    said = "There is no spool #404 in Spoolman."
    assert answer["success"] is False and answer["flagged"] == [{"id": 2, "type": "spool"}]
    assert answer["failed"] == [{"id": 404, "type": "spool", "msg": said}]
    assert answer["msg"] == said + TAIL
    assert lines(env, "no spool #404") == [("🏷️ " + said + TAIL, "WARNING")]


def test_a_list_read_that_fails_reads_each_spool_on_its_own(env):
    add_spool(env, 1, "LR-MDB-1", needs_label_print=True)
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False)
    env["fake"].list_reads_fail = True
    answer = _flags([{"id": 1, "type": "spool"}, {"id": 2, "type": "spool"}])
    assert answer["success"] is True
    assert answer["already"] == [{"id": 1, "type": "spool"}] and answer["flagged"] == [{"id": 2, "type": "spool"}]
    assert _patched(env) == [("spool", 2)]


def test_a_refused_write_says_why_in_words_and_escapes_the_log_line(env, monkeypatch):
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False)
    refuse_writes(env, monkeypatch, status=500, body="<b>database is locked</b>")
    answer = _flags([{"id": 2, "type": "spool"}])
    said = "Spool #2 wasn't flagged for a new label: Spoolman refused it: <b>database is locked</b>."
    assert answer["failed"] == [{"id": 2, "type": "spool", "msg": said}], answer
    assert answer["msg"] == said + TAIL
    logged = lines(env, "wasn't flagged")
    assert len(logged) == 1 and "&lt;b&gt;database is locked&lt;/b&gt;" in logged[0][0], logged
    assert "<b>" not in logged[0][0]
    assert "spoolman.test" not in answer["msg"]


def test_a_write_whose_answer_was_lost_and_landed_counts(env):
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False)
    _lose(env, "/api/v1/spool/2")
    answer = _flags([{"id": 2, "type": "spool"}])
    assert answer == {"success": True, "flagged": [{"id": 2, "type": "spool"}], "already": [], "failed": []}
    assert wire(env, "spool", 2) == "true"


def test_a_write_fcc_cant_settle_says_it_cant_tell(env, monkeypatch):
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False)
    _lose_and_go_quiet(env, monkeypatch, "/api/v1/spool/2")
    answer = _flags([{"id": 2, "type": "spool"}])
    said = "FCC couldn't tell whether spool #2 was flagged for a new label (Spoolman didn't answer in time)."
    assert answer["failed"] == [{"id": 2, "type": "spool", "msg": said, "unsure": True}], answer
    assert answer["msg"] == said + TAIL


def test_the_same_label_twice_is_one_write(env):
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False)
    answer = _flags([{"id": 2, "type": "spool"}, {"id": "2", "type": "spool"}, {"id": 2.0, "type": "spool"}])
    assert answer["flagged"] == [{"id": 2, "type": "spool"}] and _patched(env) == [("spool", 2)]


def test_many_failures_name_three_then_count_and_the_log_names_each(env):
    answer = _flags([{"id": n, "type": "spool"} for n in (401, 402, 403, 404, 405)])
    words = [f"There is no spool #{n} in Spoolman." for n in (401, 402, 403, 404, 405)]
    assert answer["msg"] == (" ".join(words[:3]) + " And 2 more labels weren't flagged: the Activity Log "
                             "names each." + TAIL)
    assert lines(env, "no spool #401") == [("🏷️ " + " ".join(words) + TAIL, "WARNING")]


def test_a_malformed_body_is_refused_with_nothing_read(env):
    add_spool(env, 2, "LR-MDB-1", needs_label_print=False)
    for body in ({}, {"items": []}, {"items": "2"}, {"items": [{"id": True, "type": "spool"}]},
                 {"items": [{"id": "L-12", "type": "spool"}]}, {"items": [{"id": 2, "type": "location"}]},
                 {"items": [{"id": 2.5, "type": "spool"}]}, {"items": [2]},
                 # The review of Group 70, r1-5: only ASCII digits ('²' was an HTML 500, '٥٧'
                 # spool 57).
                 {"items": [{"id": "²", "type": "spool"}]}, {"items": [{"id": "٥٧", "type": "spool"}]},
                 {"items": [{"id": n, "type": "spool"} for n in range(501)]}):
        answer = _post("/api/print_queue/set_flags", body, status=400)
        assert answer["success"] is False and answer["msg"], (body, answer)
    assert env["fake"].gets == [] and env["fake"].patches == []
    assert spoolman_api.label_flag(env["fake"].extra("spool", 2)) is False
