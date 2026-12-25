"""Group 67.5 on the page, under node's `vm` (no browser, no container): the real
inv_cmd.js and inv_details.js.

- processScan had no branch for the Prusament scan's `prusament_url` answer, whose
  only status is `fetch_failed` (the spool was found, its Prusament page couldn't be
  read): the scan said nothing at all. It now toasts the server's words for 7 s, a
  warning, with its own words for an older server's answer that has none.
- Merge Filament, stopped part-way (the server answers the spools it moved and those
  it couldn't, each with its words), toasted "Merge failed: Some spools could not be
  re-parented; source filament left in place." Its words now name the spools moved and
  the spools left (past three, a count, as logic._undo_names), say why, and say that
  Merge again moves the rest: the source filament is kept. The flow itself is driven
  in a browser by Group 67.7's test.

The attributes manager's toasts (inv_config.js) keep their state inside a closure a
node harness can't reach; Group 67.7's browser test drives them. RED on 508843bc
where the case says so.
"""
from __future__ import annotations

import json

import pytest

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)
from test_head_load_confirm_js import PRELUDE, SCAN

WORDS = "Couldn't read that spool's Prusament page, so nothing was changed. Check the connection and scan it again."


def _scan_answer(tmp_path, answer):
    body = """
answerWith('/api/identify_scan', [%s]);
window.processScan('https://prusament.com/spool/17705/5b1a183b26/', 'barcode');
await __settle(200);
return { toasts: toasts(), scans: posts('/api/identify_scan').map((p) => p.text) };
""" % json.dumps(answer)
    res = run_js(tmp_path, SCAN, PRELUDE + body)
    assert res["unhandled"] == [], res["unhandled"]
    assert res["scans"] == ["https://prusament.com/spool/17705/5b1a183b26/"], res
    return res


def test_a_prusament_page_fcc_couldnt_read_is_said(tmp_path):
    """RED on 508843bc: no toast."""
    res = _scan_answer(tmp_path, {"type": "prusament_url", "status": "fetch_failed", "spool_id": "17705",
                                  "msg": "The server's own words."})
    assert {"msg": "The server's own words.", "type": "warning"} in res["toasts"], res["toasts"]


def test_an_older_servers_answer_with_no_words_gets_the_pages(tmp_path):
    res = _scan_answer(tmp_path, {"type": "prusament_url", "status": "fetch_failed", "spool_id": "17705"})
    assert {"msg": WORDS, "type": "warning"} in res["toasts"], res["toasts"]


def _merge_words(tmp_path, moved, left):
    body = "return { words: _mergeStoppedWords(11, 12, %s, %s) };" % (json.dumps(moved), json.dumps(left))
    res = run_js(tmp_path, ["inv_core.js", "inv_details.js"], body)
    assert res["unhandled"] == [], res["unhandled"]
    return res["words"]


LOCKED = "Spoolman refused it: database is locked"


@pytest.mark.parametrize("moved, left, words", [
    ([1, 2], [{"spool_id": 4, "error": LOCKED}],
     "Merge stopped part-way: moved spools #1 and #2 to filament #12, but couldn't move spool #4 "
     "(Spoolman refused it: database is locked). Filament #11 is kept: Merge again moves the rest."),
    ([1, 2, 3, 5, 6], [{"spool_id": 4, "error": LOCKED}, {"spool_id": 7, "error": LOCKED}],
     "Merge stopped part-way: moved 5 spools to filament #12, but couldn't move spools #4 and #7 "
     "(Spoolman refused it: database is locked). Filament #11 is kept: Merge again moves the rest."),
    ([], [{"spool_id": 4, "error": LOCKED}, {"spool_id": 7, "error": "Spoolman didn't answer in time."}],
     "Merge stopped: couldn't move spools #4 and #7 (Spoolman refused it: database is locked, and other "
     "reasons: the Activity Log has each), so nothing was moved. Filament #11 is kept: Merge again to try again."),
], ids=["some_moved", "counted_past_three", "none_moved_two_reasons"])
def test_a_merge_that_stopped_part_way_names_its_spools(tmp_path, moved, left, words):
    """RED on 508843bc: no such words (the toast said only "Merge failed: Some spools
    could not be re-parented; source filament left in place.")."""
    assert _merge_words(tmp_path, moved, left) == words
