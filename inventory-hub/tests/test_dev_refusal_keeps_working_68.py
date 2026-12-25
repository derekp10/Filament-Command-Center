"""Group 68's review (half 1, A1 / A10 / B4): dev's FCC whose config names prod's Spoolman keeps
working and says why, and a field list FCC couldn't read never resets a field.

68.4 made `config_loader.get_api_urls` raise `DevRefusesProdSpoolman` on dev while the config names
prod's Spoolman, so nothing is sent there. The review found three callers it took down instead:
  - A1: `/api/logs` (and the heartbeat's logs section, which calls it) asked for the address
    outside its try: it answered an HTML 500, so the Activity Log line saying why was never shown;
  - A10: the field re-check thread read the address outside its try in `_read_field_keys` (and
    `ensure_extra_field` did too): it stopped for good with "FCC's re-check of its Spoolman fields
    stopped", and nothing restarts it until FCC restarts;
  - any other route that reads Spoolman answered an HTML 500, where its page reads JSON.
And B4 (older than 68.11, in its domain): `ensure_extra_field` POSTed a bare {name, field_type}
when the field list answered an HTTP error, so Spoolman reset that field's order, unit and default.

Offline: every request is recorded and refused (the config names 127.0.0.1:7912, so even a request
that slipped through would reach nothing off this PC).

RED on ecfdb201 (before the review's fixes): every case here but the last two (B4's control and the
prod-side check) fails there.
"""
from __future__ import annotations

import types

import pytest

from test_prod_guard_68_4 import config_file, fcc  # noqa: F401  (fixtures)


@pytest.fixture
def dev_on_prod(fcc, monkeypatch):  # noqa: F811
    """Dev's FCC (FCC_DEV=1) whose config names prod's Spoolman. Every request is recorded and
    refused, so a test can say nothing was sent."""
    import requests
    import spoolman_api
    sent = []

    def record(*args, **kwargs):
        sent.append((args, kwargs))
        raise requests.ConnectionError("tripwire: a dev-refusal test sent a request")

    for verb in ("get", "post", "put", "patch", "delete", "request"):
        monkeypatch.setattr(requests, verb, record)
    for level in ("info", "warning", "error", "critical"):
        monkeypatch.setattr(spoolman_api.state.logger, level, lambda *a, **k: None)
    monkeypatch.setenv("FCC_DEV", "1")
    fcc.file.write({"server_ip": "127.0.0.1", "spoolman_port": 7912})
    return types.SimpleNamespace(sent=sent, lines=fcc.lines, cl=fcc.cl)


@pytest.fixture
def client(monkeypatch):
    import app
    # An uncaught error answers as it would for the page. Through monkeypatch, so the flag is put
    # back after the test: set here and left, it changed how every later test's routes answered an
    # error (the check of Group 68's review fixes).
    monkeypatch.setattr(app.app, "testing", False)
    return app.app.test_client()


def test_the_activity_log_route_answers_with_the_log_and_says_spoolman_is_down(dev_on_prod, client):
    """A1: the page reads why from the Activity Log, so /api/logs must answer."""
    r = client.get("/api/logs")
    assert r.status_code == 200, r.get_data(as_text=True)[:200]
    body = r.get_json()
    assert isinstance(body.get("logs"), list)
    assert body["status"] == {"spoolman": False}
    assert dev_on_prod.sent == [], "the health check went out"
    assert any(cat == "ERROR" and "runs as dev" in msg for cat, msg in dev_on_prod.lines), dev_on_prod.lines


def test_the_heartbeats_logs_section_is_the_log_not_an_error(dev_on_prod, client):
    """The heartbeat's logs section calls the same route: it must hold the log, or the page draws no
    list at all (its renderer reads `logs` of the section)."""
    r = client.get("/api/dashboard_pulse?include=logs,status")
    assert r.status_code == 200
    section = r.get_json().get("logs")
    assert isinstance(section, dict) and isinstance(section.get("logs"), list), section
    assert dev_on_prod.sent == []


def test_a_route_that_reads_spoolman_answers_json_in_words(dev_on_prod, client):
    """Any other route that reads Spoolman answers the refusal as JSON, never an HTML 500."""
    r = client.get("/api/print_queue/pending")
    assert r.status_code == 503, (r.status_code, r.get_data(as_text=True)[:200])
    body = r.get_json()
    assert body["success"] is False and body["error"] == "dev_refuses_prod_spoolman", body
    assert "runs as dev" in body["msg"] and "Settings" in body["msg"], body["msg"]
    assert dev_on_prod.sent == []


def test_reading_the_field_list_says_why_instead_of_raising(dev_on_prod):
    """A10: the field re-check's read answers 'couldn't read', so the re-check waits."""
    import spoolman_api
    keys, why = spoolman_api._read_field_keys("spool", quiet=True)
    assert keys is None and "runs as dev" in why, why
    assert dev_on_prod.sent == []


def test_the_field_recheck_waits_instead_of_stopping(dev_on_prod, monkeypatch):
    """A10: with the config naming prod, each pass waits for Spoolman (nothing tried, nothing sent),
    and the thread never stops on its own."""
    import spoolman_api
    errors = []
    monkeypatch.setattr(spoolman_api.state.logger, "error", lambda msg, *a, **k: errors.append(msg))
    waited = []
    item = ("check", "spool", "container_slot", "Container Slot", "text")
    spoolman_api.recheck_fields([item], waits=[0, 0, 0], wait=lambda s: waited.append(s))
    assert len(waited) == 3, waited
    assert [e for e in errors if "stopped" in e] == [], errors
    assert dev_on_prod.sent == []


def test_registering_a_field_says_fcc_cant_tell_instead_of_raising(dev_on_prod):
    """A10: FCC's start and the re-check register fields through ensure_extra_field."""
    import spoolman_api
    spoolman_api.forget_field_note()
    assert spoolman_api.ensure_extra_field("spool", "container_slot", "Container Slot", "text") is False
    note = spoolman_api.last_field_note()
    assert note.get("unsure") is True and "runs as dev" in note.get("why", ""), note
    assert dev_on_prod.sent == []


@pytest.fixture
def fields_sm(monkeypatch):
    """spoolman_api's requests on a stand-in: GET /field/<entity> answers `answer`, every POST is
    kept (B4)."""
    import requests
    import spoolman_api
    from spoolman_extra_fake import _Resp
    calls = {"posts": [], "answer": _Resp(503, {"message": "busy (test)"})}

    def get(url, **kw):
        return calls["answer"]

    def post(url, json=None, **kw):  # noqa: A002
        calls["posts"].append((url, json))
        return _Resp(200, {})

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(spoolman_api.config_loader, "get_api_urls", lambda: ("http://sm.test", ""))
    for level in ("info", "warning", "error"):
        monkeypatch.setattr(spoolman_api.state.logger, level, lambda *a, **k: None)
    return calls


def test_a_field_list_answered_with_an_error_sends_no_field(fields_sm):
    """B4: a list Spoolman answered with an HTTP error can't show whether the field is there; a bare
    POST would reset its order, unit and default (Spoolman's POST replaces the whole definition).
    Nothing is sent, and the note says FCC can't tell."""
    import spoolman_api
    spoolman_api.forget_field_note()
    assert spoolman_api.ensure_extra_field("filament", "nozzle_temp_max", "Nozzle Temp Max", "text") is False
    assert fields_sm["posts"] == []
    note = spoolman_api.last_field_note()
    assert note.get("unsure") is True and "busy (test)" in note.get("why", ""), note


def test_a_field_list_that_answers_still_sets_a_missing_field_up(fields_sm):
    """B4's control (passes before the fix too): a list that answers and lacks the field still
    gets it set up."""
    import spoolman_api
    from spoolman_extra_fake import _Resp
    fields_sm["answer"] = _Resp(200, [])
    spoolman_api.forget_field_note()
    assert spoolman_api.ensure_extra_field("filament", "nozzle_temp_max", "Nozzle Temp Max", "text") is True
    assert [u for u, _b in fields_sm["posts"]] == ["http://sm.test/api/v1/field/filament/nozzle_temp_max"]
    assert spoolman_api.last_field_note() == {"added": True}


def test_prods_fcc_is_unchanged(fcc, client, monkeypatch):  # noqa: F811
    """Without FCC_DEV the logs route asks prod's Spoolman as before (passes before the fix too)."""
    import requests
    asked = []
    monkeypatch.setattr(requests, "get", lambda url, **kw: asked.append(url) or types.SimpleNamespace(ok=True))
    fcc.file.write({"server_ip": "127.0.0.1", "spoolman_port": 7912})
    r = client.get("/api/logs")
    assert r.status_code == 200 and r.get_json()["status"] == {"spoolman": True}
    assert asked == ["http://127.0.0.1:7912/api/v1/health"]
