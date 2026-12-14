"""Group 67.1: a read of one spool or filament never hands back Spoolman's error
body as the record (the task file's C1 and C2).

spoolman_api.get_spool / get_filament handed back Spoolman's parsed body whatever
its status: a 404's {"message": "No spool with ID 57 found."}, a 500's
{"message": "database is locked"} and an auth proxy's 401 are truthy dicts, so a
caller's `if not rec` never fired, and about 25 callers read the error as the
spool. The move engine's step 4 is one: a 5xx body read as a spool with no
location, and the move went ahead past its "can't read it, so it isn't moved"
guard.

Now:
  get_spool(sid) / get_filament(fid) answer the record (a dict whose id is the
  one asked for, compared as numbers: "0057" asks Spoolman for 57) or None.
  get_spool_answer / get_filament_answer answer
    (record, True)  the record,
    (gone, True)    Spoolman's 404: a dict with no id, never empty,
    (None, True)    anything else Spoolman sent: a 5xx, any other 4xx (an auth
                    proxy's 401, a 422), a body that isn't JSON, or a 2xx that
                    isn't the record asked for,
    (None, False)   no answer.
  A read that gives no record leaves one hub.log WARNING line saying what came
  back, at most once a minute for each spool or filament: the buffer refresh
  reads every 5 s, and the details windows on every sync pulse.

The real helpers over the repo's Spoolman fake; the engine through
tests/move_engine_harness with the spool's read answered by Spoolman's own body
and read by the REAL get_spool. Red on dev c35c9f17 (git archive) where the base
read the body as the record: the 404 / 5xx / 401 / 422 / other-record cases of
the plain helpers, the 401 / 422 / other-record cases of the *_answer helpers,
the log line, the engine and the L200 guard's 401.
"""
from __future__ import annotations

import os
import re
import sys

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import app as flask_app  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from move_engine_harness import IDLE, FakeSpoolman, LocationsStore, run_move  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake, _Resp  # noqa: E402

SM = "http://spoolman.test:7913"
TIMEOUT = requests.exceptions.ReadTimeout(
    "HTTPConnectionPool(host='spoolman.test', port=7913): Read timed out. (read timeout=3)")
GONE_57 = {"message": "No spool with ID 57 found."}          # dev's 0.27.1, word for word
LOCKED = {"message": "database is locked"}
PROXY_401 = {"detail": "Not authenticated"}
UNPROCESSABLE = {"detail": [{"type": "int_parsing", "loc": ["path", "spool_id"],
                             "msg": "Input should be a valid integer"}]}


class _NotJson:
    """An answer whose body isn't JSON (a proxy's page): requests' .json() raises."""

    def __init__(self, status=200, text="<html>Bad Gateway</html>"):
        self.status_code, self.ok, self.text = status, 200 <= status < 300, text

    def json(self):
        raise requests.exceptions.JSONDecodeError("Expecting value", self.text, 0)


@pytest.fixture
def answer(monkeypatch):
    """answer(resp_or_exc): every Spoolman GET answers it (an exception is raised)."""
    asked = []

    def _set(reply):
        def _get(url, *a, **k):
            asked.append(str(url))
            if isinstance(reply, BaseException):
                raise reply
            return reply
        monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
        monkeypatch.setattr(spoolman_api.requests, "get", _get)
        return asked
    return _set


@pytest.fixture
def hub(monkeypatch):
    """Every line state.logger (hub.log) is handed, as (LEVEL, text)."""
    lines = []
    for level in ("debug", "info", "warning", "error", "critical", "exception"):
        monkeypatch.setattr(state.logger, level,
                            lambda msg, *a, _lv=level.upper(), **k: lines.append((_lv, str(msg))))
    return lines


def _about(hub, kind, rid):
    return [(lv, line) for lv, line in hub if re.search(rf"\b{kind} {rid}\b", line)]


def _record(kind, rid, **fields):
    return {"id": rid, "extra": {}, **fields}


# Each answer that isn't the record, with what the *_answer helpers make of it.
NOT_THE_RECORD = [
    ("spoolman_404", lambda kind: _Resp(404, {"message": f"No {kind} with ID 57 found."}), "gone"),
    ("server_500", lambda kind: _Resp(500, LOCKED), "unread"),
    ("bad_gateway_502_page", lambda kind: _NotJson(502), "unread"),
    ("auth_proxy_401", lambda kind: _Resp(401, PROXY_401), "unread"),
    ("unprocessable_422", lambda kind: _Resp(422, UNPROCESSABLE), "unread"),
    ("ok_not_json", lambda kind: _NotJson(200), "unread"),
    ("ok_another_record", lambda kind: _Resp(200, _record(kind, 58)), "unread"),
    ("ok_a_list", lambda kind: _Resp(200, [_record(kind, 57)]), "unread"),
    ("ok_no_id", lambda kind: _Resp(200, {"name": "PLA"}), "unread"),
    ("ok_bool_id", lambda kind: _Resp(200, {"id": True}), "unread"),
    ("no_answer", lambda kind: TIMEOUT, "none"),
]


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("rec, rid, want", [
    ({"id": 57}, 57, True),
    ({"id": 57}, "57", True),
    ({"id": 57}, "0057", True),
    ({"id": 57}, " 57 ", True),
    ({"id": 57.0}, 57, True),
    ({"id": 58}, 57, False),
    ({"id": 57.5}, 57, False),
    ({"id": True}, 1, False),
    ({"id": None}, 57, False),
    ({}, 57, False),
    ({"message": "No spool with ID 57 found."}, 57, False),
    ([{"id": 57}], 57, False),
    (None, 57, False),
    ({"id": 57}, "abc", False),
    ({"id": 57}, None, False),
])
def test_a_record_is_the_one_asked_for(rec, rid, want):
    assert spoolman_api.is_record_of(rec, rid) is want


# ---------------------------------------------------------------------------
# get_spool / get_filament: the record or None (C1)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["spool", "filament"])
@pytest.mark.parametrize("name, reply, _what", NOT_THE_RECORD, ids=[c[0] for c in NOT_THE_RECORD])
def test_the_plain_reader_never_hands_back_what_isnt_the_record(answer, hub, kind, name, reply, _what):
    answer(reply(kind))
    read = spoolman_api.get_spool if kind == "spool" else spoolman_api.get_filament
    assert read(57) is None


@pytest.mark.parametrize("kind", ["spool", "filament"])
def test_the_plain_reader_hands_back_the_record(answer, hub, kind):
    asked = answer(_Resp(200, _record(kind, 57, comment="ok")))
    read = spoolman_api.get_spool if kind == "spool" else spoolman_api.get_filament
    rec = read(57)
    assert rec["id"] == 57 and rec["comment"] == "ok"
    assert asked == [f"{SM}/api/v1/{kind}/57"]
    assert _about(hub, kind, 57) == [], "a good read logs nothing"


def test_a_spool_asked_for_as_0057_is_spool_57(monkeypatch):
    fake = SpoolmanHTTPFake()
    fake.add("spool", 57, location="SHELF-1")
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    assert spoolman_api.get_spool("0057")["id"] == 57
    assert spoolman_api.get_spool_answer("0057")[0]["id"] == 57


# ---------------------------------------------------------------------------
# The *_answer helpers: only a 404 is "no such record" (C2)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["spool", "filament"])
@pytest.mark.parametrize("name, reply, what", NOT_THE_RECORD, ids=[c[0] for c in NOT_THE_RECORD])
def test_the_answer_helpers_say_what_came_back(answer, hub, kind, name, reply, what):
    answer(reply(kind))
    read = spoolman_api.get_spool_answer if kind == "spool" else spoolman_api.get_filament_answer
    rec, answered = read(57)
    if what == "gone":
        assert answered is True
        assert isinstance(rec, dict) and rec and "id" not in rec
    elif what == "unread":
        assert (rec, answered) == (None, True)
    else:
        assert (rec, answered) == (None, False)


@pytest.mark.parametrize("kind", ["spool", "filament"])
@pytest.mark.parametrize("body", [{}, [], "gone", {"id": 57, "message": "No such record."}])
def test_a_404_is_gone_whatever_its_json_body(answer, hub, kind, body):
    """A 404 with an odd JSON body still reads as Spoolman's "no such record": a
    dict with no id, never empty (a caller tests its truth to tell "gone" from
    "couldn't read")."""
    answer(_Resp(404, body))
    read = spoolman_api.get_spool_answer if kind == "spool" else spoolman_api.get_filament_answer
    rec, answered = read(57)
    assert answered is True
    assert isinstance(rec, dict) and rec and "id" not in rec


@pytest.mark.parametrize("kind", ["spool", "filament"])
def test_the_answer_helpers_hand_back_the_record(answer, hub, kind):
    answer(_Resp(200, _record(kind, 57)))
    read = spoolman_api.get_spool_answer if kind == "spool" else spoolman_api.get_filament_answer
    rec, answered = read(57)
    assert answered is True and rec["id"] == 57


# ---------------------------------------------------------------------------
# One hub.log line a minute per record (C2)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["spool", "filament"])
def test_a_read_that_gives_no_record_says_so_once_a_minute(answer, hub, kind):
    plain = spoolman_api.get_spool if kind == "spool" else spoolman_api.get_filament
    told = spoolman_api.get_spool_answer if kind == "spool" else spoolman_api.get_filament_answer
    answer(_Resp(500, LOCKED))
    plain(57)
    plain(57)
    told(57)
    lines = _about(hub, kind, 57)
    assert len(lines) == 1, lines
    level, line = lines[0]
    assert level == "WARNING"
    assert "HTTP 500" in line and "database is locked" in line, line

    plain(58)                                    # another record: its own line
    assert len(_about(hub, kind, 58)) == 1

    # A minute later the same record is said again.
    key = (kind, 57)
    spoolman_api._READ_LINES[key] -= spoolman_api._READ_LINE_EVERY_S + 1
    plain(57)
    assert len(_about(hub, kind, 57)) == 2


def test_no_answer_names_the_address_it_asked(answer, hub):
    answer(TIMEOUT)
    spoolman_api.get_spool(57)
    [(level, line)] = _about(hub, "spool", 57)
    assert level == "WARNING"
    assert f"{SM}/api/v1/spool/57" in line and "ReadTimeout" in line, line


def test_a_404_is_said_with_its_body(answer, hub):
    answer(_Resp(404, GONE_57))
    spoolman_api.get_spool_answer(57)
    [(_level, line)] = _about(hub, "spool", 57)
    assert "HTTP 404" in line and "No spool with ID 57 found." in line, line


# ---------------------------------------------------------------------------
# Callers that test only the answer's truth now fail closed
# ---------------------------------------------------------------------------

PRINTER_MAP = {f"XL-{n}": {"printer_name": "XL", "position": n - 1} for n in (1, 2)}
ROWS = [
    {"LocationID": "LR", "Type": "Room", "Max Spools": "0"},
    {"LocationID": "XL", "Type": "Printer", "Max Spools": "0", "parent_id": "LR",
     "toolheads": [{"location_id": f"XL-{n}", "position": n - 1} for n in (1, 2)]},
    *[{"LocationID": f"XL-{n}", "Type": "Tool Head", "Max Spools": "1", "parent_id": "XL"} for n in (1, 2)],
    {"LocationID": "CR-SHELF", "Type": "Shelf", "Max Spools": "12", "parent_id": "LR"},
    {"LocationID": "LR-MDB-1", "Type": "Dryer Box", "Max Spools": "4", "parent_id": "LR",
     "extra": {"slot_targets": {"1": "XL-1"}}},
]


@pytest.mark.parametrize("target", ["CR-SHELF", "XL-1"])
@pytest.mark.parametrize("reply", [(500, LOCKED), (401, PROXY_401), (422, UNPROCESSABLE)],
                         ids=["server_500", "auth_proxy_401", "unprocessable_422"])
def test_the_move_engine_never_moves_a_spool_it_read_as_an_error_body(target, reply):
    """Step 4 reads each moving spool's record and refuses the move when it can't
    (it can't tell whether the spool is leaving a printing head). An error body
    used to read as a spool with no location, and the move went ahead."""
    sm = FakeSpoolman({57: {"location": "XL-2", "extra": {}}}, error_answers={57: reply})
    res = run_move(sm, probe=IDLE, store=LocationsStore(ROWS), printer_map=PRINTER_MAP,
                   target=target, raw_spools=[57], origin="buffer")
    assert res["status"] == "error", res
    assert sm.writes == [], "nothing is written for a spool FCC couldn't read"
    assert "could not read #57 from Spoolman" in res["msg"]


GONE_WORDS = "#57 isn't in Spoolman any more: take it out of the scan buffer"


def test_a_deleted_spool_in_the_buffer_holds_back_no_other_spool():
    """Review of 67.1 (F2): Spoolman's 404 for one buffered spool refused the whole
    move ("could not read #57"), so a spool deleted in Spoolman blocked every move of
    the scan buffer it sat in, and the words said nothing of why. Before 67.1 its
    error body read as a record and only its own write failed. A spool that isn't in
    Spoolman is on no head: it gets its own failure, saying so, and the rest move.
    RED on 508843bc: nothing moved."""
    sm = FakeSpoolman({58: {"location": "", "extra": {}}, 59: {"location": "", "extra": {}}},
                      error_answers={57: (404, GONE_57)})
    res = run_move(sm, probe=IDLE, store=LocationsStore(ROWS), printer_map=PRINTER_MAP,
                   target="CR-SHELF", raw_spools=[57, 58, 59], origin="buffer")
    assert res["status"] == "success", res
    assert sm.direct_at("CR-SHELF") == [58, 59]
    assert sorted(sid for sid, _data in sm.writes) == [58, 59], "nothing is written for #57"
    assert res["failures"] == {"57": GONE_WORDS}, res["failures"]


def test_a_deleted_spool_alone_is_not_moved_and_says_why():
    """Review of 67.1 (F2): with nothing else to move, the move is refused in words
    that say the spool isn't in Spoolman, never that FCC couldn't read it."""
    sm = FakeSpoolman({}, error_answers={57: (404, GONE_57)})
    res = run_move(sm, probe=IDLE, store=LocationsStore(ROWS), printer_map=PRINTER_MAP,
                   target="CR-SHELF", raw_spools=[57], origin="buffer")
    assert res["status"] == "error" and sm.writes == [], res
    assert res["msg"] == "Not moved: #57 isn't in Spoolman any more. Take it out of the scan buffer.", res
    assert res["failures"] == {"57": GONE_WORDS}, res["failures"]


@pytest.mark.parametrize("slot", [{}, {"picked_slot": "3"}], ids=["slotless", "picked_slot"])
def test_a_deleted_spool_alone_into_a_box_says_why_too(slot):
    """The review of Group 67 (A1): one spool moving into a multi-slot Dryer Box with no
    slot (or the picker's free slot) is read at step 3, to pick its slot, before step 4,
    and a 404 there said "couldn't read #57 from Spoolman to pick a slot in LR-MDB-1".
    RED on ae9e6595."""
    sm = FakeSpoolman({}, error_answers={57: (404, GONE_57)})
    res = run_move(sm, probe=IDLE, store=LocationsStore(ROWS), printer_map=PRINTER_MAP,
                   target="LR-MDB-1", raw_spools=[57], origin="buffer", **slot)
    assert res["status"] == "error" and sm.writes == [], res
    assert res["msg"] == "Not moved: #57 isn't in Spoolman any more. Take it out of the scan buffer.", res
    assert res["failures"] == {"57": GONE_WORDS}, res["failures"]


@pytest.mark.parametrize("reply", [(500, LOCKED), TIMEOUT], ids=["server_500", "no_answer"])
def test_a_spool_fcc_couldnt_read_alone_into_a_box_still_says_couldnt_read(reply):
    """The control: a read that may work next time keeps its words."""
    sm = FakeSpoolman({}, error_answers={57: reply})
    res = run_move(sm, probe=IDLE, store=LocationsStore(ROWS), printer_map=PRINTER_MAP,
                   target="LR-MDB-1", raw_spools=[57], origin="buffer")
    assert res["status"] == "error" and sm.writes == [], res
    assert res["msg"] == "Not moved: couldn't read #57 from Spoolman to pick a slot in LR-MDB-1.", res


@pytest.mark.parametrize("reply", [(500, LOCKED), TIMEOUT], ids=["server_500", "no_answer"])
def test_a_deleted_spool_beside_one_fcc_couldnt_read_still_moves_nothing(reply):
    """A spool FCC couldn't read still refuses the whole move (it may be leaving a
    printing head); the deleted one's failure says it isn't in Spoolman."""
    sm = FakeSpoolman({59: {"location": "", "extra": {}}}, error_answers={57: (404, GONE_57), 58: reply})
    res = run_move(sm, probe=IDLE, store=LocationsStore(ROWS), printer_map=PRINTER_MAP,
                   target="CR-SHELF", raw_spools=[57, 58, 59], origin="buffer")
    assert res["status"] == "error" and sm.writes == [], res
    assert "could not read #58 from Spoolman" in res["msg"], res
    assert res["failures"]["57"] == GONE_WORDS, res["failures"]
    assert res["failures"]["58"] == "could not read the spool from Spoolman", res["failures"]


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as c:
        yield c


def test_the_prusament_weights_guard_calls_an_auth_proxys_401_couldnt_read(client, monkeypatch, hub):
    """The L200 guard (Group 66.10) read a 401's JSON body as Spoolman's 404 and
    said "There is no Spool #57 in Spoolman." of a spool behind a login."""
    fake = SpoolmanHTTPFake()
    fake.add("spool", 57, initial_weight=1000, used_weight=100, spool_weight=200)
    fake.script("GET", "/api/v1/spool/57", (401, PROXY_401))
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    monkeypatch.setattr(spoolman_api.requests, "patch", fake.patch)
    monkeypatch.setattr(state, "add_log_entry", lambda *a, **k: None)
    r = client.post("/api/spool/prusament_apply_weights",
                    json={"id": 57, "updates": {"initial_weight": 1012}, "keep": "used"})
    d = r.get_json()
    assert d["status"] != "success", d
    assert "Couldn't read Spool #57" in d["msg"], d
    assert fake.patches == [], "nothing is written"


# ---------------------------------------------------------------------------
# The scan doors: ID: / SPL: / FIL: say "not found" only for Spoolman's 404
# ---------------------------------------------------------------------------

@pytest.fixture
def scan_fake(monkeypatch):
    """A Spoolman fake every request goes to, and the Activity Log lines."""
    fake = SpoolmanHTTPFake()
    fake.add("filament", 12, name="Galaxy Black", extra={})
    fake.add("spool", 57, filament={"id": 12, "name": "Galaxy Black"}, location="SHELF-1", extra={})
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    monkeypatch.setattr(spoolman_api.requests, "patch", fake.patch)
    monkeypatch.setattr(spoolman_api, "_RAW_EXTRAS_RETRY_DELAY_S", 0)
    logged = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: logged.append((msg, a[0] if a else None)))
    fake.logged = logged
    return fake


SCAN_ANSWERS = [
    ("server_500", (500, LOCKED)),
    ("auth_proxy_401", (401, PROXY_401)),
    ("no_answer", TIMEOUT),
]


@pytest.mark.parametrize("text", ["ID:57", "SPL:57"])
@pytest.mark.parametrize("name, reply", SCAN_ANSWERS, ids=[c[0] for c in SCAN_ANSWERS])
def test_a_spool_scan_fcc_couldnt_read_says_so_and_does_nothing(client, scan_fake, text, name, reply):
    scan_fake.script("GET", "/api/v1/spool/57", reply, reply)
    d = client.post("/api/identify_scan", json={"text": text, "source": "barcode"}).get_json()
    # An error answer, never type "spool": the page adds a scanned spool's card from
    # that answer (the route itself never touches the buffer).
    assert d == {"type": "error", "msg": "Couldn't read spool #57 from Spoolman, so the scan did nothing. "
                                         "Scan it again in a moment."}, d
    assert scan_fake.patches == [], "no label is written"
    warn = [m for m, lv in scan_fake.logged if lv == "WARNING"]
    assert any("Couldn't read spool #57 from Spoolman" in m for m in warn), scan_fake.logged


@pytest.mark.parametrize("text", ["ID:57", "SPL:57"])
def test_a_scan_of_a_deleted_spool_is_not_found_and_does_nothing(client, scan_fake, text):
    del scan_fake.records["spool"][57]               # Spoolman's own 404 body
    d = client.post("/api/identify_scan", json={"text": text, "source": "barcode"}).get_json()
    assert d == {"type": "error", "msg": "Spool #57 not found"}, d
    assert scan_fake.patches == []


@pytest.mark.parametrize("name, reply", SCAN_ANSWERS, ids=[c[0] for c in SCAN_ANSWERS])
def test_a_filament_scan_fcc_couldnt_read_says_so_and_does_nothing(client, scan_fake, name, reply):
    scan_fake.script("GET", "/api/v1/filament/12", reply, reply)
    d = client.post("/api/identify_scan", json={"text": "FIL:12", "source": "barcode"}).get_json()
    assert d == {"type": "error", "msg": "Couldn't read filament #12 from Spoolman, so the scan did nothing. "
                                         "Scan it again in a moment."}, d
    assert scan_fake.patches == [], "no label is written"


def test_a_scan_of_a_deleted_filament_is_not_found(client, scan_fake):
    del scan_fake.records["filament"][12]
    d = client.post("/api/identify_scan", json={"text": "FIL:12", "source": "barcode"}).get_json()
    assert d == {"type": "error", "msg": "Filament #12 not found"}, d
    assert scan_fake.patches == []


def test_a_good_spool_scan_still_joins_as_the_spool(client, scan_fake):
    d = client.post("/api/identify_scan", json={"text": "ID:57", "source": "keyboard"}).get_json()
    assert d["type"] == "spool" and d["id"] == 57 and d["location"] == "SHELF-1", d


def test_a_bare_numbers_wrong_guess_is_no_warning(client, scan_fake, hub):
    """Review of 67.1 (F4): a bare number is tried as a spool, then as a filament, so
    Spoolman's 404 for the wrong guess is expected; it wrote a hub.log WARNING about
    a record nobody asked for. It is an INFO line now, outside the once-a-minute
    limit, so a door's read of that record right after still says what came back.
    RED on 508843bc: a WARNING."""
    d = client.post("/api/identify_scan", json={"text": "12", "source": "keyboard"}).get_json()
    assert d["type"] == "filament" and d["id"] == 12, d
    about = _about(hub, "spool", 12)
    assert about and all(lv == "INFO" for lv, _line in about), about
    spoolman_api.get_spool(12)
    assert [lv for lv, _line in _about(hub, "spool", 12)][-1] == "WARNING", hub


def test_a_bare_numbers_guess_that_gets_no_record_still_warns(client, scan_fake, hub):
    """Only Spoolman's 404 is a quiet guess: a 5xx is still a WARNING (and the scan
    says it couldn't check the number, Group 67.6)."""
    scan_fake.script("GET", "/api/v1/spool/57", (500, LOCKED))
    d = client.post("/api/identify_scan", json={"text": "57", "source": "keyboard"}).get_json()
    assert d["type"] == "error", d
    assert [lv for lv, _line in _about(hub, "spool", 57)] == ["WARNING"], hub


def test_the_outcome_of_an_earlier_read_is_never_this_ones(answer, hub):
    """A door asks why ITS read gave nothing: an outcome of an earlier read of the
    same record on this thread is cleared first, and another record's is never
    read as this one's."""
    answer(_Resp(500, LOCKED))
    spoolman_api.get_spool(57)
    assert spoolman_api.read_outcome("spool", 57) == "unread"
    assert spoolman_api.read_outcome("spool", 58) is None
    assert spoolman_api.read_outcome("filament", 57) is None
    spoolman_api.forget_read_outcomes()
    assert spoolman_api.read_outcome("spool", 57) is None
    answer(_Resp(404, GONE_57))
    spoolman_api.get_spool("0057")
    assert spoolman_api.read_outcome("spool", 57) == "gone"
    assert spoolman_api.couldnt_read("spool", 57) is False
    answer(TIMEOUT)
    spoolman_api.get_spool(57)
    assert spoolman_api.couldnt_read("spool", 57) is True


# ---------------------------------------------------------------------------
# The record routes, the details routes, Delete, Mark Printed / set_flag, the
# backfill: Spoolman's 404 in its own words, any other answer "couldn't read"
# ---------------------------------------------------------------------------

@pytest.fixture
def door_fake(monkeypatch):
    """scan_fake's Spoolman, with DELETE wired too, and the spool extras the
    archive edge writes (Spoolman refuses a PATCH carrying one it doesn't know)."""
    fake = SpoolmanHTTPFake(fields={"spool": [
        {"key": k, "field_type": "text", "name": k}
        for k in ("container_slot", "physical_source", "physical_source_slot",
                  "fcc_pre_archive_location", "fcc_pre_box_location", "fcc_pre_audit_location")]})
    fake.add("vendor", 4, name="Prusament", empty_spool_weight=193)
    fake.add("filament", 12, name="Galaxy Black", vendor={"id": 4, "name": "Prusament",
                                                         "empty_spool_weight": 193}, extra={})
    fake.add("spool", 57, filament={"id": 12, "name": "Galaxy Black"}, location="SHELF-1",
             initial_weight=1000, used_weight=100, extra={})
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    monkeypatch.setattr(spoolman_api.requests, "get", fake.get)
    monkeypatch.setattr(spoolman_api.requests, "patch", fake.patch)
    monkeypatch.setattr(spoolman_api.requests, "delete", fake.delete)
    monkeypatch.setattr(spoolman_api, "_RAW_EXTRAS_RETRY_DELAY_S", 0)
    import print_deduct
    monkeypatch.setattr(print_deduct.config_loader, "get_api_urls", lambda: (SM, "http://fb.test"))
    logged = []
    monkeypatch.setattr(state, "add_log_entry", lambda msg, *a, **k: logged.append((msg, a[0] if a else None)))
    fake.logged = logged
    for name in ("_FIELD_SCHEMA_CACHE", "_SPOOLMAN_VERSION_CACHE"):
        getattr(spoolman_api, name, {}).clear()
    return fake


UNREAD = [("server_500", (500, LOCKED)), ("auth_proxy_401", (401, PROXY_401)), ("no_answer", TIMEOUT)]
UNREAD_IDS = [c[0] for c in UNREAD]


@pytest.mark.parametrize("kind, rid", [("spool", 57), ("filament", 12)])
def test_the_record_routes_say_no_such_record(client, door_fake, kind, rid):
    del door_fake.records[kind][rid]
    r = client.get(f"/api/{kind}s/{rid}")
    assert r.status_code == 404
    assert r.get_json() == {"success": False, "msg": f"There is no {kind} #{rid} in Spoolman."}


@pytest.mark.parametrize("kind, rid", [("spool", 57), ("filament", 12)])
@pytest.mark.parametrize("name, reply", UNREAD, ids=UNREAD_IDS)
def test_the_record_routes_say_couldnt_read(client, door_fake, kind, rid, name, reply):
    door_fake.script("GET", f"/api/v1/{kind}/{rid}", reply)
    r = client.get(f"/api/{kind}s/{rid}")
    assert r.status_code == 502
    assert r.get_json() == {"success": False,
                            "msg": f"Couldn't read {kind} #{rid} from Spoolman. Try again in a moment."}


@pytest.mark.parametrize("kind, rid", [("spool", 57), ("filament", 12)])
def test_the_record_routes_still_answer_the_record(client, door_fake, kind, rid):
    d = client.get(f"/api/{kind}s/{rid}").get_json()
    assert d["success"] is True and d["data"]["id"] == rid


@pytest.mark.parametrize("kind, rid", [("spool", 57), ("filament", 12)])
@pytest.mark.parametrize("name, reply", UNREAD, ids=UNREAD_IDS)
def test_the_details_routes_say_why_in_error(client, door_fake, kind, rid, name, reply):
    ok = client.get(f"/api/{kind}_details?id={rid}")
    assert ok.status_code == 200 and ok.get_json()["id"] == rid
    door_fake.script("GET", f"/api/v1/{kind}/{rid}", reply)
    unread = client.get(f"/api/{kind}_details?id={rid}")
    assert unread.status_code == 502
    assert unread.get_json() == {"error": f"Couldn't read {kind} #{rid} from Spoolman. Try again in a moment."}
    del door_fake.records[kind][rid]
    gone = client.get(f"/api/{kind}_details?id={rid}")
    assert gone.status_code == 404
    assert gone.get_json() == {"error": f"There is no {kind} #{rid} in Spoolman."}
    odd = client.get(f"/api/{kind}_details?id=57%3Cb%3E")
    assert odd.status_code == 404 and "<b>" not in odd.get_data(as_text=True)


@pytest.mark.parametrize("name, reply", UNREAD, ids=UNREAD_IDS)
def test_delete_spool_deletes_nothing_it_couldnt_read(client, door_fake, name, reply):
    door_fake.script("GET", "/api/v1/spool/57", reply)
    r = client.delete("/api/spool/57")
    assert r.status_code == 502
    assert r.get_json() == {"success": False, "error": "Couldn't read spool #57, so nothing was deleted."}
    assert door_fake.delete_log == [] and 57 in door_fake.records["spool"]


def test_delete_spool_of_a_deleted_spool_says_there_is_none(client, door_fake):
    del door_fake.records["spool"][57]
    r = client.delete("/api/spool/57")
    assert r.status_code == 404
    assert r.get_json() == {"success": False, "error": "There is no spool #57 in Spoolman."}
    assert door_fake.delete_log == []


def test_delete_spool_still_deletes_and_escapes_its_name(client, door_fake):
    door_fake.records["spool"][57]["filament"]["name"] = 'Silk <Gold> & "Co"'
    r = client.delete("/api/spool/57")
    assert r.get_json() == {"success": True, "deleted_spool_id": 57}
    [line] = [m for m, _lv in door_fake.logged if "Deleted Spool" in m]
    assert "Silk &lt;Gold&gt; &amp;" in line and "<Gold>" not in line


def test_a_label_batch_never_prints_a_row_from_an_answer_that_isnt_the_spool(client, door_fake, monkeypatch,
                                                                               tmp_path):
    """Review of 67.1 (tests-T3): the label CSV made a row of whatever get_spool handed
    back, so Spoolman's 404 or 5xx body became a label, "Unknown ... 0g" with a good QR,
    and its message one of the row's columns. Only a spool's own record is a row now.
    Group 70.1 says which: Spoolman's 404 (#60) leaves the queue, and a spool FCC
    couldn't read writes no spool label at all, the kind staying queued
    (tests/test_label_batch_70.py has the rest). RED on c35c9f17."""
    import labels_csv
    for sid in (61, 62, 63):
        door_fake.add("spool", sid, filament={"id": 12, "name": "Galaxy Black"}, location="SHELF-1", extra={})
    door_fake.script("GET", "/api/v1/spool/61", (500, LOCKED))
    door_fake.script("GET", "/api/v1/spool/62", (401, PROXY_401))
    door_fake.script("GET", "/api/v1/spool/63", TIMEOUT)
    monkeypatch.setattr(labels_csv.config_loader, "load_config",
                        lambda: {"print_settings": {"csv_path": str(tmp_path / "labels.csv")}})
    for sid in (61, 62, 63):
        d = client.post("/api/print_batch_csv",
                        json={"ids": [57, 60, sid], "mode": "spool", "clear_old": True}).get_json()
        assert d["success"] is False and d["count"] == 0 and d["written"] == [], d
        assert d["gone"] == [{"id": 60, "why": "it is no longer in Spoolman"}], d
        assert [u["id"] for u in d["unread"]] == [sid], d
        assert not (tmp_path / "labels_spool.csv").exists()
        for words in ("database is locked", "Not authenticated", "No spool with ID", "message", "detail"):
            assert words not in d["msg"], (words, d["msg"])


@pytest.mark.parametrize("route", ["mark_printed", "set_flag"])
@pytest.mark.parametrize("kind, rid", [("spool", 57), ("filament", 12)])
def test_the_label_status_writes_say_which_read_failed(client, door_fake, route, kind, rid):
    door_fake.script("GET", f"/api/v1/{kind}/{rid}", (500, LOCKED))
    d = client.post(f"/api/print_queue/{route}", json={"id": rid, "type": kind}).get_json()
    assert d == {"success": False, "msg": f"Couldn't read {kind} #{rid} from Spoolman, so nothing was changed. "
                                          "Try again in a moment."}
    del door_fake.records[kind][rid]
    d = client.post(f"/api/print_queue/{route}", json={"id": rid, "type": kind}).get_json()
    assert d == {"success": False, "msg": f"There is no {kind} #{rid} in Spoolman."}
    assert door_fake.patches == []


@pytest.mark.parametrize("route", ["mark_printed", "set_flag"])
def test_a_refused_label_status_write_is_said_in_words(client, door_fake, route):
    door_fake.script("PATCH", "/api/v1/spool/57", (500, LOCKED))
    d = client.post(f"/api/print_queue/{route}", json={"id": 57, "type": "spool"}).get_json()
    assert d == {"success": False, "msg": "Spoolman refused it: database is locked"}, d


@pytest.mark.parametrize("name, reply", UNREAD, ids=UNREAD_IDS)
def test_the_backfill_changes_nothing_for_a_filament_it_couldnt_read(client, door_fake, name, reply):
    door_fake.script("GET", "/api/v1/filament/12", reply)
    r = client.post("/api/backfill_spool_weights/12")
    assert r.status_code == 502
    assert r.get_json()["msg"] == ("Couldn't read filament #12 from Spoolman, so no spool was changed. "
                                   "Try again in a moment.")
    assert door_fake.patches == []
    del door_fake.records["filament"][12]
    r = client.post("/api/backfill_spool_weights/12")
    assert r.status_code == 404 and r.get_json()["msg"] == "Filament #12 not found."


def test_a_filament_edit_whose_before_wasnt_read_says_so(client, door_fake):
    """It never draws a made-up "∅ → new" for a value it didn't read."""
    door_fake.records["filament"][12]["comment"] = "old note"
    door_fake.script("GET", "/api/v1/filament/12", (500, LOCKED))
    d = client.post("/api/update_filament", json={"id": 12, "data": {"comment": "new note"}}).get_json()
    assert d["success"] is True, d
    [line] = [m for m, _lv in door_fake.logged if "Filament #12 edited" in m]
    assert "(before not read)" in line and "comment → new note" in line, line
    assert "∅" not in line


def test_a_filament_edit_with_its_before_still_draws_old_to_new(client, door_fake):
    door_fake.records["filament"][12]["comment"] = "old note"
    d = client.post("/api/update_filament", json={"id": 12, "data": {"comment": "new note"}}).get_json()
    assert d["success"] is True, d
    [line] = [m for m, _lv in door_fake.logged if "Filament #12 edited" in m]
    assert "comment: old note → new note" in line and "before not read" not in line, line


def test_a_weight_save_whose_before_wasnt_read_still_says_what_it_did(client, door_fake):
    """The weight line used to be skipped after a read blip; now it says the
    before wasn't read, with no made-up 0.0g before figures."""
    door_fake.script("GET", "/api/v1/spool/57", (500, LOCKED))       # the route's own read
    d = client.post("/api/spool/update", json={"id": 57, "updates": {"used_weight": 300}}).get_json()
    assert d["status"] == "success", d
    lines = [m for m, _lv in door_fake.logged if "Spool #57" in m and "Weight" in m]
    assert len(lines) == 1, door_fake.logged
    assert "before not read" in lines[0] and "0.0g ➔" not in lines[0], lines[0]
    assert d["auto_archived"] is False


def test_a_spool_archived_long_ago_is_not_archived_by_a_save_whose_before_wasnt_read(client, door_fake):
    rec = door_fake.records["spool"][57]
    rec.update(archived=True, location="", used_weight=1000)
    door_fake.script("GET", "/api/v1/spool/57", (500, LOCKED))       # the route's own read
    d = client.post("/api/spool/update", json={"id": 57, "updates": {"used_weight": 1000}}).get_json()
    assert d["status"] == "success", d
    assert d["auto_archived"] is False, "it was archived before this save"


def test_a_save_that_archives_is_still_said_with_no_before(client, door_fake):
    door_fake.script("GET", "/api/v1/spool/57", (500, LOCKED))       # the route's own read
    d = client.post("/api/spool/update", json={"id": 57, "updates": {"used_weight": 1000}}).get_json()
    assert d["status"] == "success", d
    assert door_fake.records["spool"][57]["archived"] is True
    assert d["auto_archived"] is True


def test_a_save_that_archives_blind_and_is_taken_off_its_place_is_still_said(client, door_fake):
    """Review of 67.1 (found by two reviewers): with neither this route's read nor
    update_spool's own, the weigh-out fallback's `archived: true` archives the
    spool where it stands, and the save's take-off writes it again. That second
    write's own read (the spool archived now) must not stand for what it was
    before this save: the answer said auto_archived false, and the empty-weight
    prompt never came."""
    door_fake.script("GET", "/api/v1/spool/57",
                     (500, LOCKED),        # the route's own read
                     (500, LOCKED))        # update_spool's own read
    d = client.post("/api/spool/update",
                    json={"id": 57, "updates": {"used_weight": 1000, "archived": True}}).get_json()
    assert d["status"] == "success", d
    rec = door_fake.records["spool"][57]
    assert rec["archived"] is True and rec["location"] == "", rec
    assert d["auto_archived"] is True, d
