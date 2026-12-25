"""Unit tests for `delete_spool`, `delete_filament`, and
`get_spools_for_filament` in `spoolman_api`.

Mocked HTTP — no real Spoolman. Verifies the contract:
  - Both delete helpers return True on success / False on failure.
  - LAST_SPOOLMAN_ERROR is populated on every failure path with the
    Spoolman rejection body, and cleared to None on success.
  - get_spools_for_filament filters by nested filament.id correctly
    and tolerates malformed entries.
"""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import spoolman_api as sm


def _resp(ok: bool, status: int = 200, text: str = "ok") -> MagicMock:
    m = MagicMock()
    m.ok = ok
    m.status_code = status if not ok else 200
    m.text = text
    return m


class TestDeleteSpool:
    def test_success_returns_true_clears_error(self):
        sm.LAST_SPOOLMAN_ERROR = "stale"
        with patch("spoolman_api.requests.delete", return_value=_resp(True)):
            result = sm.delete_spool(42)
        assert result is True
        assert sm.LAST_SPOOLMAN_ERROR is None

    def test_http_failure_returns_false_populates_error(self):
        with patch("spoolman_api.requests.delete",
                   return_value=_resp(False, status=409, text="spool has dependencies")):
            result = sm.delete_spool(42)
        assert result is False
        assert "409" in sm.LAST_SPOOLMAN_ERROR
        assert "dependencies" in sm.LAST_SPOOLMAN_ERROR

    def test_transport_exception_returns_false_with_message(self):
        with patch("spoolman_api.requests.delete",
                   side_effect=Exception("connection refused")):
            result = sm.delete_spool(42)
        assert result is False
        assert "connection refused" in sm.LAST_SPOOLMAN_ERROR


class TestDeleteFilament:
    def test_success_returns_true_clears_error(self):
        sm.LAST_SPOOLMAN_ERROR = "stale"
        with patch("spoolman_api.requests.delete", return_value=_resp(True)):
            result = sm.delete_filament(7)
        assert result is True
        assert sm.LAST_SPOOLMAN_ERROR is None

    def test_http_failure_populates_error_body(self):
        with patch("spoolman_api.requests.delete",
                   return_value=_resp(False, status=409, text="filament has child spools")):
            result = sm.delete_filament(7)
        assert result is False
        assert "child spools" in sm.LAST_SPOOLMAN_ERROR

    def test_transport_exception(self):
        with patch("spoolman_api.requests.delete",
                   side_effect=Exception("timeout")):
            result = sm.delete_filament(7)
        assert result is False
        assert "timeout" in sm.LAST_SPOOLMAN_ERROR


class TestReadFilamentSpools:
    """Group 67.2 (C3): the one strict per-filament spool read, which replaced
    get_spools_for_filament. These pins changed on purpose: the old helper read
    every spool, filtered in FCC, skipped a malformed entry, and answered [] for a
    refused or failed read, which the delete cascade read as "no spools" and went
    straight on to delete the filament."""

    @staticmethod
    def _ok(listed):
        resp = MagicMock()
        resp.ok = True
        resp.status_code = 200
        resp.json = MagicMock(return_value=listed)
        return resp

    def test_asks_by_filament_id_and_archived_as_asked(self):
        with patch("spoolman_api.config_loader.get_api_urls", return_value=("http://sm", "")),              patch("spoolman_api.requests.get", return_value=self._ok([])) as get:
            assert sm.read_filament_spools(7, allow_archived=True) == ([], None)
            assert sm.read_filament_spools("7") == ([], None)
        urls = [c.args[0] for c in get.call_args_list]
        assert urls == ["http://sm/api/v1/spool?filament.id=7&allow_archived=true",
                        "http://sm/api/v1/spool?filament.id=7"]

    def test_hands_back_the_filaments_spools(self):
        listed = [{"id": 1, "filament": {"id": 7, "name": "PLA"}},
                  {"id": 3, "filament": {"id": 7, "name": "PLA"}, "archived": True}]
        with patch("spoolman_api.requests.get", return_value=self._ok(listed)):
            spools, why = sm.read_filament_spools(7, allow_archived=True)
        assert why is None and [s["id"] for s in spools] == [1, 3]

    def test_leaves_out_an_archived_spool_it_wasnt_asked_for(self):
        listed = [{"id": 1, "filament": {"id": 7}}, {"id": 3, "filament": {"id": 7}, "archived": True}]
        with patch("spoolman_api.requests.get", return_value=self._ok(listed)):
            spools, why = sm.read_filament_spools(7)
        assert why is None and [s["id"] for s in spools] == [1]

    def test_refuses_a_list_holding_another_filaments_spool(self):
        """Spoolman answers every spool to a query name it doesn't know."""
        listed = [{"id": 1, "filament": {"id": 7}}, {"id": 2, "filament": {"id": 8}}]
        with patch("spoolman_api.requests.get", return_value=self._ok(listed)):
            spools, why = sm.read_filament_spools(7)
        assert spools is None
        assert why["kind"] == "foreign" and why["foreign"] == [(2, 8)] and why["retry"] is False
        assert why["words"] == "Spoolman listed spool #2 under filament #7, but it belongs to filament #8."

    def test_refuses_an_entry_that_isnt_a_spool_record(self):
        for entry in ({"id": 1}, {"id": True, "filament": {"id": 7}}, {"filament": {"id": 7}}, "x"):
            with patch("spoolman_api.requests.get", return_value=self._ok([{"id": 2, "filament": {"id": 7}}, entry])):
                spools, why = sm.read_filament_spools(7)
            assert spools is None and why["kind"] == "unread", entry
            assert why["words"] == "Spoolman's answer couldn't be read."

    def test_a_refused_read_is_no_empty_list(self):
        resp = MagicMock()
        resp.ok = False
        resp.status_code = 500
        resp.text = '{"message": "database is locked"}'
        with patch("spoolman_api.requests.get", return_value=resp):
            spools, why = sm.read_filament_spools(7)
        assert spools is None
        assert why["kind"] == "refused" and why["status"] == 500 and why["retry"] is True
        assert why["words"] == "Spoolman refused it: database is locked."

    def test_no_answer_is_no_empty_list(self):
        with patch("spoolman_api.config_loader.get_api_urls", return_value=("http://sm", "")),              patch("spoolman_api.requests.get", side_effect=Exception("network down")):
            spools, why = sm.read_filament_spools(7)
        assert spools is None and why["kind"] == "none" and why["retry"] is True
        assert "http://sm/api/v1/spool?filament.id=7" in why["detail"]   # hub.log names the address

    def test_a_filament_number_that_isnt_one_asks_nothing(self):
        with patch("spoolman_api.requests.get") as get:
            spools, why = sm.read_filament_spools("abc")
        assert spools is None and why["kind"] == "bad_id" and not get.called
