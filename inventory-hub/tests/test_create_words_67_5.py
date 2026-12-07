"""Group 67.5: the creates, a choice added to a field, and the Prusament scan answer a
refusal in words, with the raw text where FCC keeps it.

- /api/create_filament and the /api/vendors POST answered LAST_SPOOLMAN_ERROR as it
  was ("HTTP 400: {"message": …}", requests' words with Spoolman's address). Now
  "Couldn't create the filament: <words>" (refusal_words), the raw text in hub.log.
- The Add wizard's create (/api/create_inventory_wizard) answered "Failed to create
  new Filament in Spoolman." and "…every spool creation failed. Check Spoolman logs…",
  and logged only "A spool creation failed". Now its words say why; a filament it made
  is named, so Create pressed again doesn't make it twice; each failed spool create
  logs its reason in hub.log; and a create that made some spools and not others says
  so (`create_warning`, and one escaped WARNING Activity Log line), where it answered
  success alone.
- update_extra_field_choices (both add_choice routes) answered "POST failed: <body>"
  and str(e), and logged none of its refusals, while the page's tag pickers fire these
  and drop the answers. Now each refusal is in words and leaves one escaped WARNING
  Activity Log line naming the choice and the field, with the raw text. The refused
  field-list read keeps its words and its answer's shape (Group 53.2's pin).
- The Prusament scan: a refused temp backfill answered str(e) and logged it unescaped;
  a page FCC couldn't read answered `fetch_failed` with no words (the page had no
  branch for it: tests/test_words_page_67_5_js.py).

RED on 508843bc where the case says so.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
from test_l316_charact_filament_edit_log import _direct_scan, _parsed_obj, _spools_read, _URL  # noqa: E402

REFUSED = 'HTTP 400: {"message": "Unknown extra field \'colour_code\'"}'
# Group 67's D1: refusal_words names a field Spoolman doesn't know (its quotes taken off).
REFUSED_WORDS = "Spoolman refused it: it has no field named “colour_code”"
UNREACHED = ("HTTPConnectionPool(host='192.168.1.29', port=7913): Max retries exceeded with url: "
             "/api/v1/spool (Caused by NewConnectionError('Failed to establish a new connection'))")


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        yield c


@pytest.fixture
def lines(monkeypatch):
    out = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: out.append((category, msg)))
    return out


@pytest.fixture
def hub(monkeypatch):
    out = []
    for level in ("info", "warning", "error"):
        monkeypatch.setattr(state.logger, level,
                            lambda msg, *a, _lv=level.upper(), **k: out.append((_lv, str(msg))))
    return out


def _refuses(raw):
    """A create stand-in that refuses, leaving `raw` in LAST_SPOOLMAN_ERROR as the real
    helpers do (Group 53.2)."""
    def create(data):
        spoolman_api.LAST_SPOOLMAN_ERROR = raw
        return None
    return create


# --- /api/create_filament and /api/vendors ----------------------------------------

def test_a_refused_filament_create_is_said_in_words(client, monkeypatch, hub):
    """RED on 508843bc: the msg was the raw text."""
    monkeypatch.setattr(spoolman_api, "create_filament", _refuses(REFUSED))
    r = client.post("/api/create_filament", json={"data": {"material": "PLA", "name": "X"}})
    assert r.status_code == 500
    assert r.get_json() == {"success": False, "msg": f"Couldn't create the filament: {REFUSED_WORDS}."}
    assert ("WARNING", f"Filament create refused: {REFUSED}") in hub, hub


def test_a_filament_create_that_never_reached_spoolman_names_no_address(client, monkeypatch, hub):
    monkeypatch.setattr(spoolman_api, "create_filament", _refuses(UNREACHED))
    body = client.post("/api/create_filament", json={"data": {"material": "PLA"}}).get_json()
    assert body["msg"] == "Couldn't create the filament: FCC couldn't reach Spoolman.", body
    assert any("192.168.1.29" in line for _, line in hub), "hub.log keeps the full text"


def test_the_created_line_escapes_typed_names(client, monkeypatch, lines):
    monkeypatch.setattr(spoolman_api, "create_filament", lambda data: {"id": 7})
    client.post("/api/create_filament", json={"data": {"material": "PLA <CF>", "name": "Silk <Gold> & Co"}})
    [(level, line)] = lines
    assert line == "➕ Filament #7 created (PLA &lt;CF&gt;: Silk &lt;Gold&gt; &amp; Co)", line


def test_a_refused_vendor_create_is_said_in_words(client, monkeypatch, hub, lines):
    """RED on 508843bc: the msg was the raw text."""
    monkeypatch.setattr(spoolman_api, "read_vendor_list", lambda: ([], None))
    monkeypatch.setattr(spoolman_api, "create_vendor", _refuses('HTTP 422: {"detail": [{"msg": "name too long"}]}'))
    r = client.post("/api/vendors", json={"name": "Sunlu"})
    assert r.status_code == 500
    assert r.get_json() == {"success": False,
                            "msg": 'Couldn\'t create manufacturer "Sunlu": Spoolman refused it: name too long.'}
    assert any("HTTP 422" in line for _, line in hub), hub


# --- the Add wizard's create ------------------------------------------------------

def _wizard(client, **body):
    r = client.post("/api/create_inventory_wizard", json=body)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    return r.get_json()


def _spools(*answers):
    """create_spool's stand-in: each answer in turn, a record or a refusal's raw text."""
    queue = list(answers)

    def create(payload):
        answer = queue.pop(0)
        if isinstance(answer, dict):
            spoolman_api.LAST_SPOOLMAN_ERROR = None
            return answer
        spoolman_api.LAST_SPOOLMAN_ERROR = answer
        return None
    return create


def test_a_refused_new_filament_is_said_in_words(client, monkeypatch, hub):
    """RED on 508843bc: "Failed to create new Filament in Spoolman.", whatever the reason."""
    monkeypatch.setattr(spoolman_api, "create_filament", _refuses(REFUSED))
    monkeypatch.setattr(spoolman_api, "create_spool", MagicMock())
    body = _wizard(client, filament_data={"material": "PLA", "name": "X"}, spool_data={"location": ""})
    assert body == {"success": False, "msg": f"Couldn't create the filament: {REFUSED_WORDS}."}, body
    spoolman_api.create_spool.assert_not_called()
    assert any(REFUSED in line for _, line in hub), hub


def test_a_new_filament_with_no_spool_made_is_named_so_it_isnt_made_twice(client, monkeypatch, hub):
    """RED on 508843bc: "Filament was created/found but every spool creation failed.
    Check Spoolman logs…", and a second Create made a second filament."""
    monkeypatch.setattr(spoolman_api, "create_filament", lambda data: {"id": 12})
    monkeypatch.setattr(spoolman_api, "create_spool", _spools(REFUSED, REFUSED))
    body = _wizard(client, filament_data={"material": "PLA", "name": "X"}, spool_data={"location": ""}, quantity=2)
    assert body["success"] is False and body["filament_id"] == 12, body
    assert body["msg"] == (f"Filament #12 is saved, but no spool was created: {REFUSED_WORDS}. Choose #12 "
                           "under Existing Filament to add its spools, so the filament isn't made twice."), body
    reasons = [line for lv, line in hub if lv == "ERROR" and "wasn't created" in line]
    assert reasons == [f"Wizard create: new spool 1 of 2 for filament #12 wasn't created: {REFUSED}",
                       f"Wizard create: new spool 2 of 2 for filament #12 wasn't created: {REFUSED}"], hub


def test_an_existing_filament_with_no_spool_made_says_so_plainly(client, monkeypatch):
    monkeypatch.setattr(spoolman_api, "create_spool", _spools(UNREACHED))
    body = _wizard(client, filament_id=9, spool_data={"location": ""})
    assert body["msg"] == "No spool was created: FCC couldn't reach Spoolman.", body


def test_some_spools_made_and_some_not_is_said(client, monkeypatch, lines):
    """RED on 508843bc: success alone; the spool that wasn't made went unsaid."""
    monkeypatch.setattr(spoolman_api, "create_spool",
                        _spools({"id": 101}, 'HTTP 500: {"message": "<b>database</b> is locked"}', {"id": 103}))
    body = _wizard(client, filament_id=9, spool_data={"location": ""}, quantity=3)
    assert body["success"] is True and body["created_spools"] == [101, 103], body
    assert body["create_warning"] == ("Only 2 of the 3 new spools were created: Spoolman refused it: "
                                      "<b>database</b> is locked."), body
    warnings = [line for lv, line in lines if lv == "WARNING"]
    assert warnings == ["⚠️ Wizard: only 2 of the 3 new spools of filament #9 were created: Spoolman "
                        "refused it: &lt;b&gt;database&lt;/b&gt; is locked."], lines


def test_a_create_that_made_every_spool_has_no_warning(client, monkeypatch):
    monkeypatch.setattr(spoolman_api, "create_spool", _spools({"id": 101}, {"id": 102}))
    body = _wizard(client, filament_id=9, spool_data={"location": ""}, quantity=2)
    assert body == {"success": True, "filament_id": 9, "created_spools": [101, 102]}, body


# --- a choice added to a field ----------------------------------------------------

FIELD = {"key": "filament_attributes", "name": "Filament Attributes", "field_type": "choice",
         "multi_choice": True, "choices": ["Matte"]}


def _answer(status, body, text=None):
    m = MagicMock()
    m.ok = 200 <= status < 400
    m.status_code = status
    m.json = MagicMock(return_value=body)
    m.text = text if text is not None else str(body)
    return m


@pytest.mark.parametrize("route, body", [
    ("/api/filament_attributes/add_choice", {"choice": "Silk <Gold>"}),
    ("/api/external/fields/add_choice", {"entity_type": "filament", "key": "filament_attributes",
                                         "new_choice": "Silk <Gold>"}),
], ids=["attributes_manager", "wizard"])
def test_a_refused_choice_is_said_in_words_and_logged(client, lines, route, body):
    """RED on 508843bc: "POST failed: {…}", and no line anywhere."""
    with patch("spoolman_api.requests.get", return_value=_answer(200, [FIELD])), \
         patch("spoolman_api.requests.post",
               return_value=_answer(500, None, '{"message": "database is locked"}')):
        d = client.post(route, json=body).get_json()
    assert d == {"success": False, "msg": "“Silk <Gold>” wasn't added to Filament Attributes: "
                                          "Spoolman refused it: database is locked"}, d
    assert lines == [("WARNING", "⚠️ “Silk &lt;Gold&gt;” wasn't added to Spoolman's Filament "
                                 "Attributes list: HTTP 500: {\"message\": \"database is locked\"}")], lines


def test_a_choice_spoolman_couldnt_be_reached_for_names_no_address(lines):
    with patch("spoolman_api.requests.get", side_effect=requests.exceptions.ConnectionError(UNREACHED)):
        d = spoolman_api.update_extra_field_choices("filament", "filament_attributes", ["Silk"])
    assert d == {"success": False, "msg": "“Silk” wasn't added to filament_attributes: FCC "
                                          "couldn't reach Spoolman."}, d
    [(level, line)] = lines
    assert level == "WARNING" and "192.168.1.29" in line, "the line keeps the full text"


def test_a_field_with_no_choices_is_said(lines):
    with patch("spoolman_api.requests.get", return_value=_answer(200, [dict(FIELD, key="other")])):
        d = spoolman_api.update_extra_field_choices("filament", "filament_attributes", ["Silk", "Matte"])
    assert d == {"success": False, "msg": "Spoolman has no filament_attributes field that takes choices, "
                                          "so no choice was added."}, d
    [(level, line)] = lines
    assert line.startswith("⚠️ “Silk” and “Matte” weren't added"), line


def test_a_refused_field_list_keeps_its_words_and_now_leaves_a_line(lines):
    """Group 53.2's words and answer stand (tests/test_field_choices_refused_read_53.py)."""
    with patch("spoolman_api.requests.get", return_value=_answer(503, {"message": "x"}, '{"message": "x"}')), \
         patch("spoolman_api.requests.post") as post:
        d = spoolman_api.update_extra_field_choices("filament", "filament_attributes", ["Silk"])
    assert d == {"success": False, "msg": "Spoolman's field list answered HTTP 503, so no choice was added."}
    post.assert_not_called()
    [(level, line)] = lines
    assert level == "WARNING" and "HTTP 503" in line, line


# --- the Prusament scan -----------------------------------------------------------

def test_a_refused_temp_backfill_is_said_in_words_and_logged_escaped(lines):
    """RED on 508843bc: the msg was str(e), and the line put Spoolman's text in as HTML."""
    matched = {"id": 42, "extra": {"product_url": _URL}, "filament": {"id": 7}}
    blank = {"id": 7, "name": "Prusament PLA", "settings_extruder_temp": None, "settings_bed_temp": None,
             "extra": {}}
    with patch("external_parsers.search_external", return_value=[_parsed_obj()]), _spools_read([matched]), \
         patch("spoolman_api.get_filament_answer", return_value=(blank, True)), \
         patch("spoolman_api.update_filament_or_raise",
               side_effect=spoolman_api.SpoolmanRejection('HTTP 422: {"message": "<i>bad</i> temp"}')), \
         patch("spoolman_api.update_spool") as upd:
        res = _direct_scan()
    assert res["status"] == "error", res
    assert res["msg"] == "Couldn't fill filament #7's temps from Prusament's page: Spoolman refused it: <i>bad</i> temp"
    upd.assert_not_called()
    [(level, line)] = lines
    assert level == "ERROR" and "&lt;i&gt;bad&lt;/i&gt;" in line and "<i>" not in line, line


def test_a_prusament_page_fcc_couldnt_read_answers_words(lines):
    """RED on 508843bc: no msg (and the page had no branch for it)."""
    matched = {"id": 42, "extra": {"product_url": _URL}, "filament": {"id": 7}}
    with _spools_read([matched]), patch("external_parsers.search_external", return_value=[]):
        res = _direct_scan()
    assert res == {"type": "prusament_url", "status": "fetch_failed", "spool_id": "17705",
                   "msg": "Couldn't read that spool's Prusament page, so nothing was changed. Check the "
                          "connection and scan it again."}, res
