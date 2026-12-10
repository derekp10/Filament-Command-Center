"""
Visual snapshots for Phase 1 scan toasts. Captures each toast variant so
regressions in color, border, or wording get caught automatically.

Group 68.7: each page owns its scan buffer, and its scan is answered in the page
with the route's own refusal (tests/slot_scan_answers.py, pinned by the offline
twins in test_assignment_logic.py). Answered by dev's FCC, each refusal wrote an
ERROR line to dev's Activity Log, and the tests emptied dev's buffer for nothing.
"""
from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

import slot_scan_answers
from conftest import own_the_buffer


def _goto(page: Page, base_url: str) -> None:
    page.goto(base_url)
    page.wait_for_selector("#command-buffer, #buffer-zone", timeout=10000)
    page.wait_for_timeout(800)


def _snap_toast(page: Page, name: str, snapshot, toast_selector: str) -> None:
    toast = page.locator(toast_selector).first
    expect(toast).to_be_visible(timeout=3000)
    # Snapshot just the toast element so viewport scroll doesn't affect the diff.
    snapshot(toast, name)


@pytest.mark.usefixtures("require_server")
def test_visual_toast_bad_target(page: Page, base_url: str, snapshot):
    own_the_buffer(page, [])
    slot_scan_answers.answer_in_page(page, "LOC:NOT-A-REAL-PLACE:SLOT:1",
                                     slot_scan_answers.bad_target("NOT-A-REAL-PLACE", "1"), 400)
    _goto(page, base_url)
    page.evaluate("window.processScan('LOC:NOT-A-REAL-PLACE:SLOT:1', 'test')")
    _snap_toast(page, "scan-toast-bad-target", snapshot, ".toast-msg.toast-error")


@pytest.mark.usefixtures("require_server")
def test_visual_toast_bad_slot(page: Page, base_url: str, snapshot):
    # The made-up #999 goes into this page's own buffer, never dev's shared
    # one (it stayed there and showed up in later tests' captures; readability
    # review, 2026-10-21).
    own_the_buffer(page, [])
    slot_scan_answers.answer_in_page(page, "LOC:LR-MDB-1:SLOT:99",
                                     slot_scan_answers.bad_slot("LR-MDB-1", "99", 4), 400)
    _goto(page, base_url)
    page.evaluate("state.heldSpools = [{id: 999, display: 'Test', color: 'ff0000'}]; renderBuffer();")
    page.wait_for_timeout(400)
    page.evaluate("window.processScan('LOC:LR-MDB-1:SLOT:99', 'test')")
    _snap_toast(page, "scan-toast-bad-slot", snapshot, ".toast-msg.toast-error")
