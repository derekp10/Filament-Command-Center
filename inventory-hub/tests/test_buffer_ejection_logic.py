import copy
import pytest
import sys
import os
from contextlib import contextmanager
from unittest.mock import patch, MagicMock

# Add parent directory to python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import logic

# The rows of dev's locations.json that the ejects below read (the printer map,
# the box and room rows), fixed here (Group 45.9) instead of read from the run's
# copy of dev's file, which a refresh from prod can change. DRYER_BOX,
# MMU_TOOLHEAD and PM-DB-XL-L were never rows in dev's file, so they aren't here.
_DEV_LIKE_ROWS = [
    {"LocationID": "LR", "Name": "Living Room", "Type": "Room", "Max Spools": "0", "parent_id": None},
    {"LocationID": "XL", "Name": "XL", "Type": "Printer", "Max Spools": "0", "parent_id": "LR",
     "toolheads": [{"location_id": f"XL-{n}", "position": n - 1} for n in range(1, 6)]},
    *[{"LocationID": f"XL-{n}", "Name": f"XL Tool Head {n}", "Type": "Tool Head", "Max Spools": "1",
       "parent_id": "XL"} for n in range(1, 6)],
    {"LocationID": "LR-MDB-1", "Name": "Multi-Dryer Box", "Type": "Dryer Box", "Max Spools": "4",
     "parent_id": "LR", "extra": {"slot_targets": {"1": "XL-1", "2": "XL-2", "3": "XL-3", "4": "PRINTER:XL"}}},
    {"LocationID": "LR-MDB-2", "Name": "Dryer E2", "Type": "Dryer Box", "Max Spools": "2",
     "parent_id": "LR", "extra": {"slot_targets": {"1": "XL-4", "2": "XL-5"}}},
]


@contextmanager
def _dev_like_rows():
    """locations.json holds _DEV_LIKE_ROWS. None of these ejects writes it (no
    single-slot box lets go), and the save stays a mock that says so."""
    with patch('locations_db.load_locations_list',
               side_effect=lambda *a, **k: copy.deepcopy(_DEV_LIKE_ROWS)), \
         patch('locations_db.save_locations_list') as save:
        yield
    save.assert_not_called()

@contextmanager
def _no_connections():
    """Fails the test if anything in it opens a network connection, even one the code under
    test catches and reads as an empty answer (Group 68.9: the home-slot eject below read the
    box from dev's Spoolman, and a read that failed answered [], so the test passed either way)."""
    import socket
    tried = []
    real_connect = socket.socket.connect

    def _refuse(sock, address, *args, **kwargs):
        tried.append(address)
        raise ConnectionRefusedError(f"this test opens no connection (it tried {address!r})")

    socket.socket.connect = _refuse
    try:
        yield
    finally:
        socket.socket.connect = real_connect
    assert not tried, f"the test tried to connect to {tried}: patch the read that does it"


def test_get_live_spools_data_retains_ghost_context():
    """Verify get_live_spools_data correctly infers and attaches ghost slot context."""
    
    mock_db = {
        1: {
            "id": 1,
            "location": "",
            "extra": {
                "physical_source": "DRYER_BOX",
                "physical_source_slot": "4",
                "container_slot": "99" # Suppose deployed to toolhead MMU Slot 99
            }
        }
    }
    
    def fake_get_spool(sid):
        return mock_db.get(sid)
        
    def fake_format_spool_display(data):
        return {"text": "Test Display", "color": "fff", "slot": "99"}

    with patch('spoolman_api.get_spool', side_effect=fake_get_spool):
        with patch('spoolman_api.format_spool_display', side_effect=fake_format_spool_display):
            res = logic.get_live_spools_data([1])
            
            payload = res.get('1')
            assert payload is not None
            assert payload['is_ghost'] is True
            assert payload['location'] == "DRYER_BOX"
            assert payload['slot'] == "4" # It should pull physical_source_slot since it's a ghost
            assert payload['deployed_to'] == ""

def test_smart_eject_restores_home_slot():
    """Verify perform_smart_eject restores physical_source_slot payload back to container_slot when homing."""
    mock_db = {
        "id": 1,
        "location": "MMU_TOOLHEAD",
        "extra": {
            "physical_source": "DRYER_BOX",
            "physical_source_slot": "4",
            "container_slot": "1" # Currently in slot 1 of MMU
        }
    }

    def fake_update(sid, data):
        # We want to assert the payload 'data' passed to update_spool
        assert data['location'] == "DRYER_BOX"
        assert data['extra']['physical_source'] == ""
        assert data['extra']['container_slot'] == "4" # Restored successfully
        assert data['extra']['physical_source_slot'] == ""
        return True

    # The home slot's check reads the box (Group 68.9: unpatched, it read dev's Spoolman).
    with _no_connections(), _dev_like_rows(), patch('spoolman_api.get_spool', return_value=mock_db):
        with patch('spoolman_api.update_spool', side_effect=fake_update), \
             patch('spoolman_api.get_spools_at_location_detailed', return_value=[]):
            with patch('state.add_log_entry'):
                res = logic.perform_smart_eject(1)
                assert res is True


def test_smart_eject_lands_unslotted_when_home_slot_already_claimed():
    """13.2 — if the saved home slot is already occupied by another spool
    (direct OR ghost from a different spool), perform_smart_eject must land
    the returning spool unslotted instead of creating a 2-in-1-slot
    collision that hides one of them in the dryer-box grid.

    Repro: Spool #106 returning to LR-MDB-2 slot 1, but Spool #230's ghost
    already claims slot 1 (because #230 was just deployed from there to the
    toolhead). Pre-fix: #106 landed in slot 1, render collision, one spool
    invisible. Post-fix: #106 lands unslotted in LR-MDB-2."""
    spool_106 = {
        "id": 106,
        "location": "XL-4",
        "extra": {
            "physical_source": "LR-MDB-2",
            "physical_source_slot": "1",
            "container_slot": "",
        },
    }
    other_at_box = [
        # Ghost from #230 (deployed to XL-4 but bound to LR-MDB-2 slot 1).
        {"id": 230, "slot": "1", "is_ghost": True, "location": "LR-MDB-2"},
    ]
    captured = {}

    def fake_update(sid, data):
        captured["sid"] = sid
        captured["data"] = data
        return True

    with _dev_like_rows(), patch("spoolman_api.get_spool", return_value=spool_106):
        with patch("spoolman_api.update_spool", side_effect=fake_update):
            with patch("spoolman_api.get_spools_at_location_detailed",
                       return_value=other_at_box):
                with patch("state.add_log_entry"):
                    with patch("state.logger"):
                        res = logic.perform_smart_eject(106, confirm_active_print=True)
                        assert res is True
    assert captured["sid"] == 106
    assert captured["data"]["location"] == "LR-MDB-2"
    # The whole point: slot 1 was taken, so land unslotted.
    assert captured["data"]["extra"]["container_slot"] == ""
    assert captured["data"]["extra"]["physical_source_slot"] == ""


def test_smart_eject_keeps_slot_when_only_self_claims_it():
    """13.2 sibling — the collision check must skip the returning spool's
    OWN ghost listing. Without this guard, a spool with physical_source =
    its home box would match itself and always land unslotted."""
    spool_77 = {
        "id": 77,
        "location": "XL-2",
        "extra": {
            "physical_source": "PM-DB-XL-L",
            "physical_source_slot": "2",
            "container_slot": "",
        },
    }
    # Spool 77's OWN ghost is what `get_spools_at_location_detailed` would
    # return when scanning PM-DB-XL-L — it's the spool we're moving, so it
    # shouldn't count as a collision.
    self_ghost = [
        {"id": 77, "slot": "2", "is_ghost": True, "location": "PM-DB-XL-L"},
    ]
    captured = {}

    def fake_update(sid, data):
        captured["data"] = data
        return True

    with _dev_like_rows(), patch("spoolman_api.get_spool", return_value=spool_77):
        with patch("spoolman_api.update_spool", side_effect=fake_update):
            with patch("spoolman_api.get_spools_at_location_detailed",
                       return_value=self_ghost):
                with patch("state.add_log_entry"):
                    with patch("state.logger"):
                        res = logic.perform_smart_eject(77, confirm_active_print=True)
                        assert res is True
    # Slot is restored — only the spool's own ghost was in the way.
    assert captured["data"]["extra"]["container_slot"] == "2"

def test_get_room_from_location_parsing():
    """Verify get_room_from_location parses parent rooms and filters exclusions."""
    # We must patch locations database because it tries to load it to check for printers
    with patch('locations_db.load_locations_list', return_value=[]):
        assert logic.get_room_from_location("LR-MDB-1") == "LR"
        assert logic.get_room_from_location("GAR-SHELF-5") == "GAR"
        assert logic.get_room_from_location("BOX") == "" # No hyphen
        assert logic.get_room_from_location("") == ""
        assert logic.get_room_from_location("TST-TUBE") == "" # Excluded TST
        assert logic.get_room_from_location("TEST-123") == "" # Excluded TEST
        assert logic.get_room_from_location("PM-123") == "" # Excluded PM
        assert logic.get_room_from_location("PJ-CART1") == "" # Excluded PJ
        
        # Tools/Printers are NO LONGER excluded, they generate root systems correctly
        assert logic.get_room_from_location("PRINTER-1") == "PRINTER"
        assert logic.get_room_from_location("CORE1-MMU") == "CORE1"

def test_smart_eject_with_no_home_asks_to_unassign_instead_of_the_room():
    """Group 41.8 flipped this pin on purpose (Derek's Q1, option B,
    2026-09-18): a box spool with no saved home no longer goes UP to its Room
    (LR) but to Unassigned, after one "unassign?" prompt. Unconfirmed, the eject
    asks and writes nothing; confirmed, it unassigns with the slot and trail
    cleared."""
    mock_db = {
        "id": 2,
        "location": "LR-MDB-1",
        "extra": {
            "physical_source": "",
            "physical_source_slot": "",
            "container_slot": "5"
        }
    }
    
    writes = []

    def fake_update(sid, data):
        writes.append(data)
        assert data['location'] == ""
        assert data['extra']['container_slot'] == ""
        # Verifying Ghost logic is strictly wiped on unslotted demotion
        assert data['extra']['physical_source'] == ""
        assert data['extra']['physical_source_slot'] == ""
        return True

    with patch('spoolman_api.get_spool', return_value=mock_db):
        with patch('spoolman_api.update_spool', side_effect=fake_update):
            with patch('state.add_log_entry'):
                with patch('locations_db.load_locations_list', return_value=[]):
                    assert logic.perform_smart_eject(2) == "REQUIRE_CONFIRM"
                    assert writes == [], "an unconfirmed eject wrote"
                    assert logic.perform_smart_eject(2, confirmed_unassign=True) is True
                    assert len(writes) == 1

def test_smart_eject_requires_confirm_for_unassigned():
    """Verify ejecting from a Room (or no hyphen location) requires confirmation before moving to Unassigned."""
    mock_db = {
        "id": 3,
        "location": "LR",
        "extra": {
            "physical_source": "LR-MDB-1",
            "physical_source_slot": "5"
        }
    }

    with _dev_like_rows(), patch('spoolman_api.get_spool', return_value=mock_db):
        res = logic.perform_smart_eject(3)
        assert res == "REQUIRE_CONFIRM"
        
        # When confirmed, goes to Unassigned and wipes container slot
        def fake_update_confirm(sid, data):
            assert data['location'] == ""
            assert data['extra']['container_slot'] == ""
            return True
            
        with patch('spoolman_api.update_spool', side_effect=fake_update_confirm):
            with patch('state.add_log_entry'):
                res2 = logic.perform_smart_eject(3, confirmed_unassign=True)
                assert res2 is True
