"""What /api/identify_scan answers a slot-label scan it refuses or can't load
from its buffer, for the browser tests that answer such a scan in the page
(Group 68.7). Answered by dev's FCC, the scan read dev's shared buffer, and each
refusal wrote an ERROR line to dev's Activity Log on every run. Each shape is
the route's own: the offline twins in tests/test_assignment_logic.py hold the
real route's answer equal to it, so a change to the route is red there."""
from __future__ import annotations

import json


def no_buffer(location: str, slot: str) -> dict:
    """200: the server's buffer is empty, so the page treats the scan as a pickup."""
    return {"type": "assignment", "action": "assignment_no_buffer", "location": location, "slot": slot}


def bad_target(location: str, slot: str, found_type: str = "missing") -> dict:
    """400: the place isn't one a spool can be loaded into (none, or a Room)."""
    return {"type": "assignment", "action": "assignment_bad_target", "location": location, "slot": slot,
            "found_type": found_type}


def bad_slot(location: str, slot: str, max_slots: int) -> dict:
    """400: the slot is outside the place's Max Spools."""
    return {"type": "assignment", "action": "assignment_bad_slot", "location": location, "slot": slot,
            "max_slots": max_slots}


def answer_in_page(page, text: str, body: dict, status: int) -> list:
    """Answer the page's /api/identify_scan of `text` (compared without case)
    with `body`, and pass every other request on (route.fallback). Returns the
    list of texts it answered."""
    answered = []

    def handle(route):
        try:
            sent = str((route.request.post_data_json or {}).get("text", ""))
        except ValueError:
            sent = ""
        if route.request.method == "POST" and sent.strip().upper() == text.upper():
            answered.append(sent)
            route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
        else:
            route.fallback()
    page.route("**/api/identify_scan", handle)
    return answered
