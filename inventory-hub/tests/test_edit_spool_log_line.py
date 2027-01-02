"""An Edit Spool Save leaves an Activity Log line naming the spool and what changed.

A Save of the empty spool weight left only "DIRTY SPOOL DATA: {...}" in hub.log, with no
spool number. The real route and the real update_spool run over
tests/spoolman_extra_fake.py. Made-up names only.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from unittest.mock import patch

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import routes_inventory  # noqa: E402
import spoolman_api  # noqa: E402
import state  # noqa: E402
import stock_report  # noqa: E402
from spoolman_extra_fake import SpoolmanHTTPFake  # noqa: E402

SENTINEL = "__FCC_DELETE_EXTRA__"
FILAMENT = {"id": 7, "name": "White", "material": "PLA", "color_hex": "ffffff", "weight": 1000.0,
            "vendor": {"id": 3, "name": "Acme"}, "extra": {}}
SPOOL_FIELDS = [{"key": k, "field_type": t, "name": k} for k, t in (
    ("needs_label_print", "boolean"), ("is_refill", "boolean"), ("purchase_url", "text"),
    ("product_url", "text"), ("spool_temp", "text"), ("dry_hours", "float"),
    ("physical_source", "text"), ("physical_source_slot", "text"), ("container_slot", "text"))]


@pytest.fixture
def logs(monkeypatch):
    calls = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, *a, **k: calls.append((msg, a[1] if len(a) > 1 else None)))
    monkeypatch.setattr(stock_report, "check_after_weight_change", lambda *a, **k: None)
    return calls


def _fake(extra=None, **fields):
    fake = SpoolmanHTTPFake(fields={"spool": copy.deepcopy(SPOOL_FIELDS)})
    rec = {"location": "SHELF-1", "used_weight": 100.0, "initial_weight": 1000.0, "spool_weight": 120.0,
           "archived": False, "filament": copy.deepcopy(FILAMENT)}
    rec.update(fields)
    fake.add("spool", 42, extra or {}, **rec)
    return fake


def _save(fake, spool_data, **body):
    """The test client sends the keys sorted; the line names fields in the order sent."""
    import app as app_module
    with patch.object(spoolman_api.config_loader, "get_api_urls", return_value=("http://sm.test", "http://fb")), \
            patch.object(spoolman_api.requests, "get", side_effect=fake.get), \
            patch.object(spoolman_api.requests, "patch", side_effect=fake.patch):
        return app_module.app.test_client().post("/api/edit_spool_wizard", json=dict(
            {"spool_id": 42, "spool_data": spool_data}, **body)).get_json()


def _edited(logs):
    return [m for m, _c in logs if m.startswith("✏️ #42") and " edited — " in m]


def test_the_line_names_the_spool_and_each_change(logs):
    res = _save(_fake(), {"spool_weight": 170.8, "price": 25.0, "location": "SHELF-1", "archived": False})
    assert res["success"] is True, res
    assert _edited(logs) == ["✏️ #42 Acme PLA (White) edited — Price: (empty) → 25 · "
                             "Empty spool weight: 120 g → 170.8 g"]
    assert [c for m, c in logs if " edited — " in m] == ["ffffff"]


def test_an_untouched_save_writes_no_line(logs):
    """A guard. What the page sends with nothing changed: blank comment, unticked boxes, text wrapped."""
    fake = _fake({"purchase_url": '"https://shop.example/a"'})
    res = _save(fake, {"spool_weight": 120.0, "comment": "", "archived": False, "location": "SHELF-1",
                       "extra": {"needs_label_print": False, "is_refill": False,
                                 "purchase_url": '"https://shop.example/a"'}})
    assert res["success"] is True, res
    assert _edited(logs) == []


def test_extras_use_fccs_labels_and_yes_or_no(logs):
    fake = _fake({"is_refill": "true", "purchase_url": '"https://shop.example/a"'})
    res = _save(fake, {"extra": {"needs_label_print": True, "is_refill": False, "purchase_url": SENTINEL,
                                 "container_slot": "3"}})
    assert res["success"] is True, res
    [line] = _edited(logs)
    assert line.split(" edited — ")[1].split(" · ") == [
        "Is Refill: Yes → No", "Needs Label Print: (empty) → Yes",
        "Purchase Link: https://shop.example/a → (cleared)"]
    assert SENTINEL not in line


def test_a_clear_spoolman_kept_says_not_cleared(logs, monkeypatch):
    real = spoolman_api.update_spool

    def keeps(sid, data):
        out = real(sid, data)
        out["fcc_uncleared_extras"] = ["purchase_url"]
        return out

    monkeypatch.setattr(spoolman_api, "update_spool", keeps)
    _save(_fake({"purchase_url": '"https://shop.example/a"'}), {"extra": {"purchase_url": SENTINEL}})
    assert _edited(logs)[0].endswith("Purchase Link: https://shop.example/a → (not cleared)")


def test_a_cleared_number_reads_cleared(logs):
    _save(_fake(price=25.0), {"price": None, "spool_weight": None})
    assert _edited(logs)[0].endswith("Price: 25 → (cleared) · Empty spool weight: 120 g → (cleared)")


def test_outside_text_is_cut_then_escaped(logs):
    _save(_fake(comment="old"), {"comment": "<b>" + "x" * 80})
    assert _edited(logs)[0].endswith("Comment: old → &lt;b&gt;" + "x" * 54 + "…")


def test_weights_and_archived_keep_to_their_own_lines(logs):
    """A guard. (The Location: the take-off test below.)"""
    res = _save(_fake(), {"used_weight": 200.0, "initial_weight": 950.0, "archived": True,
                          "location": "SHELF-1"})
    assert res["success"] is True, res
    assert _edited(logs) == []
    assert any("Weight updated" in m for m, _c in logs), logs
    assert any("rchived" in m for m, _c in logs), logs


def test_a_take_offs_own_keys_are_not_named(logs, monkeypatch):
    """A spool archived on a toolhead, given a comment and a new Location: the Save's first
    write blanks its Location and trail itself."""
    head = {"XL-1": {"LocationID": "XL-1", "Type": "Tool Head", "Max Spools": "1"}}
    monkeypatch.setattr(spoolman_api, "_places",
                        lambda: ({"XL-1": {"printer_name": "XL", "position": 0}}, head))
    monkeypatch.setattr(routes_inventory, "_wizard_move", lambda *a, **k: (True, True, None))
    fake = _fake({"physical_source": '"SHELF-BOX"', "container_slot": '"1"'}, location="XL-1", archived=True)
    res = _save(fake, {"comment": "back", "location": "SHELF-2", "archived": True})
    assert res["success"] is True, res
    assert _edited(logs) == ["✏️ #42 Acme PLA (White) edited — Comment: (empty) → back"]


@pytest.mark.parametrize("original, said", [
    ('"Galaxy Black"', "(Galaxy Black)"), ('""', "(White)"), (json.dumps("Noir Étoilé"), "(Noir Étoilé)")])
def test_the_spool_is_named_from_its_parsed_record(logs, original, said):
    filament = dict(copy.deepcopy(FILAMENT), extra={"original_color": original})
    _save(_fake(filament=filament), {"comment": "x"})
    assert _edited(logs) == [f"✏️ #42 Acme PLA {said} edited — Comment: (empty) → x"]


def test_a_lost_answer_names_the_spool_the_same(logs):
    fake = _fake(filament=dict(copy.deepcopy(FILAMENT), extra={"original_color": '"Galaxy Black"'}))
    fake.lose_answer[("PATCH", "/api/v1/spool/42")] = requests.exceptions.ReadTimeout("slow")
    _save(fake, {"archived": True, "comment": "used up"})
    assert _edited(logs) == ["✏️ #42 Acme PLA (Galaxy Black) edited — Comment: (empty) → used up"]


@pytest.mark.parametrize("stored, sent, said", [
    ({"price": 24.996}, {"price": 25.0}, "Price: 24.996 → 25"),
    ({"spool_weight": 170.804}, {"spool_weight": 170.8}, "Empty spool weight: 170.804 g → 170.8 g"),
    ({"comment": "x" * 70 + "a"}, {"comment": "x" * 70 + "b"}, "Comment: changed"),
    ({"comment": "a b"}, {"comment": "a\nb"}, "Comment: changed"),
    ({"comment": "old"}, {"comment": "one\r\ntwo\n\nthree"}, "Comment: old → one two three"),
    ({"comment": "old"}, {"comment": "  "}, "Comment: old → (blank)"),
])
def test_a_change_never_reads_as_none(logs, stored, sent, said):
    _save(_fake(**stored), sent)
    assert _edited(logs) == [f"✏️ #42 Acme PLA (White) edited — {said}"]


def test_a_number_fields_box_is_not_a_change(logs):
    """A field of the person's own, stored 1.5, its box holding "1.50"."""
    _save(_fake({"dry_hours": "1.5"}), {"extra": {"dry_hours": "1.50"}})
    assert _edited(logs) == []


def _unsure(logs):
    return [(m, c) for m, c in logs if "couldn't tell" in m]


def test_a_lost_answer_fcc_cant_settle_is_said(logs):
    fake = _fake()
    fake.lose_answer[("PATCH", "/api/v1/spool/42")] = requests.exceptions.ReadTimeout(
        "HTTPConnectionPool(host='sm.test', port=80): Read timed out.")
    res = _save(fake, {"comment": "x"})
    assert res["may_have_saved"] is True, res
    assert _unsure(logs) == [("⚠️ #42 Acme PLA (White): FCC couldn't tell whether its changes saved: "
                              "Spoolman didn't answer in time.", "ffffff")]
    assert _edited(logs) == []


def test_a_warning_that_cant_be_built_changes_no_answer(logs, monkeypatch):
    """A guard."""
    monkeypatch.setattr(spoolman_api, "spool_ref", lambda *a: 1 / 0)
    fake = _fake()
    fake.lose_answer[("PATCH", "/api/v1/spool/42")] = requests.exceptions.ReadTimeout("slow")
    assert _save(fake, {"comment": "x"})["may_have_saved"] is True


def test_a_lost_answer_read_back_as_landed_is_logged(logs):
    fake = _fake()
    fake.lose_answer[("PATCH", "/api/v1/spool/42")] = requests.exceptions.ReadTimeout("slow")
    res = _save(fake, {"archived": True, "comment": "used up"})
    assert res["success"] is True, res
    assert _edited(logs) == ["✏️ #42 Acme PLA (White) edited — Comment: (empty) → used up"]


def test_a_refused_write_logs_no_edit_line(logs):
    """A guard."""
    fake = _fake()
    fake.script("PATCH", "/api/v1/spool/42", (400, {"message": "no"}))
    assert _save(fake, {"comment": "x"})["success"] is False
    assert _edited(logs) == [] and _unsure(logs) == []


def test_it_is_written_when_the_filament_half_is_refused(logs, monkeypatch):
    monkeypatch.setattr(spoolman_api, "update_filament", lambda *a, **k: None)
    res = _save(_fake(), {"comment": "x"}, filament_id=7, filament_data={"name": "Gold"})
    assert res["success"] is False and res["spool_saved"] is True, res
    assert len(_edited(logs)) == 1


def test_a_line_that_cant_be_built_never_fails_the_save(logs, monkeypatch):
    """A guard."""
    monkeypatch.setattr(spoolman_api, "spool_ref", lambda *a: 1 / 0)
    assert _save(_fake(), {"comment": "x"})["success"] is True


def test_hub_log_says_which_spool(logs, monkeypatch):
    said = []
    monkeypatch.setattr(state.logger, "info", lambda msg, *a, **k: said.append(msg))
    _save(_fake(), {"comment": "x"})
    assert any(str(m).startswith("DIRTY SPOOL DATA (Spool #42): ") for m in said), said
