"""Group 70's review: every test browser keeps a print queue of its own (conftest.own_the_queue).

FCC keeps the label print queue since the review (print_queue_store.py, routes_state_pulse.py).
Each browser used to keep its own queue in localStorage, so a label a browser test queued stayed
in that test's browser. With FCC keeping it, the label would go to dev's queue: it would show in
the next test's count and list, and stay in dev's queue for Derek to find. So every context a
test makes answers the page's queue requests from a queue of its own (conftest._own_at_birth,
and the `context` fixture), by FCC's own rule for a label and in FCC's answers.

Offline: a stand-in page records the routes, and each request is handed to them as Playwright
hands it over (newest route first). The stand-in's answers are held to the real routes'
(app.test_client over a fresh store in tmp_path), step by step: status, body and revision.
Red on a8bec395 (the group before its review's fixes), with print_queue_store.py dropped in
so the file imports: all 8 (no own_the_queue there).
"""
from __future__ import annotations

import fnmatch
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as app_module  # noqa: E402
import conftest  # noqa: E402
import print_queue_store  # noqa: E402
import state  # noqa: E402

BASE = "http://localhost:8000"


class _Request:
    def __init__(self, method, path, body=None, raw=None):
        self.method = method
        self.url = BASE + path
        self._raw = raw if raw is not None else (None if body is None else json.dumps(body))

    @property
    def post_data_json(self):
        # Playwright's: the body parsed as JSON, which raises for a body that isn't JSON.
        if self._raw is None:
            return None
        return json.loads(self._raw)


class _Route:
    def __init__(self, request):
        self.request = request
        self.answer = None
        self.fell_back = False

    def fulfill(self, status=200, content_type=None, body=None, headers=None):
        self.answer = (status, json.loads(body), dict(headers or {}))

    def fallback(self, **_kw):
        self.fell_back = True


class _Page:
    """A page or a context: what own_the_queue and own_the_buffer register on it."""

    def __init__(self):
        self.routes = []
        self.context = self

    def route(self, pattern, handler):
        self.routes.append((pattern, handler))

    def patterns(self):
        return [p for p, _h in self.routes]

    def send(self, method, path, body=None, raw=None):
        for pattern, handler in reversed(self.routes):
            if fnmatch.fnmatchcase(path, pattern.replace("**", "", 1)):
                route = _Route(_Request(method, path, body, raw))
                handler(route)
                if not route.fell_back:
                    return route.answer
        return None


@pytest.fixture
def client():
    return app_module.app.test_client()


@pytest.fixture
def store(monkeypatch, tmp_path):
    """A fresh queue file in tmp_path, read as FCC reads it at its start."""
    monkeypatch.setattr(print_queue_store, "_STORE_PATH", str(tmp_path / "data" / "print_queue.json"))
    monkeypatch.setattr(print_queue_store, "_KEPT", False)
    monkeypatch.setattr(print_queue_store, "_UNREADABLE", None)
    monkeypatch.setattr(print_queue_store, "_REV", 0)
    monkeypatch.setattr(print_queue_store, "_SAID", set())
    monkeypatch.setattr(state, "GLOBAL_QUEUE", [])
    print_queue_store.load()


def _real(client, method, path, body=None, raw=None):
    if method == "GET":
        r = client.get(path)
    elif raw is not None:
        r = client.post(path, data=raw, content_type="application/json")
    else:
        r = client.post(path, json=body)
    headers = {k: v for k, v in r.headers.items() if k.startswith("X-FCC-Queue")}
    return r.status_code, r.get_json(), headers


def _n(rev):
    return int(str(rev).rsplit(":", 1)[1])


def _same(real, mine, step):
    """The stand-in answered as FCC did: its status, its body (a revision by its count,
    since each names its own owner), and its revision header."""
    r_status, r_body, r_head = real
    m_status, m_body, m_head = mine
    assert m_status == r_status, (step, real, mine)
    if isinstance(r_body, dict) and "rev" in r_body:
        assert _n(m_body["rev"]) == _n(r_body["rev"]), (step, real, mine)
        r_body = {k: v for k, v in r_body.items() if k != "rev"}
        m_body = {k: v for k, v in m_body.items() if k != "rev"}
    assert m_body == r_body, (step, real, mine)
    if "X-FCC-Queue-Rev" in r_head:
        assert _n(m_head["X-FCC-Queue-Rev"]) == _n(r_head["X-FCC-Queue-Rev"]), (step, real, mine)
        # FCC keeps the queue, so a test's page hands over no copy of its own.
        assert m_head["X-FCC-Queue-Kept"] == "yes", (step, mine)


STEPS = [
    ("GET", "/api/state/queue", None, None),
    ("POST", "/api/state/queue/add", {"items": [
        {"id": 57, "type": "spool", "display": "#57 Galaxy Black"},
        {"id": 57, "type": "spool", "display": "again"},
        {"id": True, "type": "spool"},
        {"id": 1, "type": "sticker"},
        {"id": "SHELF-1", "type": "location", "display": "Shelf"},
        {"id": 12.0, "type": "filament"},
        {"id": 58}]}, None),
    ("GET", "/api/state/queue", None, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": 57, "type": "spool"}]}, None),
    ("POST", "/api/state/queue/remove", {"keys": ["spool:57", "spool:999", True, 12]}, None),
    ("POST", "/api/state/queue/remove", {"keys": ["filament:12"]}, None),
    ("GET", "/api/state/queue", None, None),
    ("POST", "/api/state/queue/add", {"items": "not a list"}, None),
    ("POST", "/api/state/queue/remove", {"keys": {"spool:58": True}}, None),
    ("POST", "/api/state/queue/add", None, "[1, 2]"),
    ("POST", "/api/state/queue/remove", None, "not json"),
    ("POST", "/api/state/queue", {"queue": [{"id": 70, "type": "spool", "display": "old page"}]}, None),
    ("GET", "/api/state/queue", None, None),
    ("POST", "/api/state/queue", {"queue": "not a list"}, None),
    # Group 70b.6: a label's copies.
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "copies": 3}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "copies": 3}, None),
    ("GET", "/api/state/queue", None, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": 70, "type": "spool"}]}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "copies": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:999", "copies": 2}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "copies": 11}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "copies": True}, None),
    ("POST", "/api/state/queue/copies", {"copies": 2}, None),
    ("POST", "/api/state/queue/copies", None, "not json"),
    # Group 70b.6: a card's 🖨️ pressed again adds a copy to what is held, at most 10.
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 9}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 1}, None),
    ("GET", "/api/state/queue", None, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:999", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 0}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 11}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": True}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": "1"}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 1, "copies": 2}, None),
    ("POST", "/api/state/queue/copies", {"add": 1}, None),
    # Group 70b.7: the queue window's − and + step by one, never below 1 (❌ takes a label off),
    # and an older page's set of a label no print job holds works as before.
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": -1}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": -9}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": -1}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": 2}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": -1}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "add": -10}, None),
    ("POST", "/api/state/queue/copies", {"key": "spool:70", "copies": 4}, None),
    ("GET", "/api/state/queue", None, None),
    ("POST", "/api/state/queue/clear", {}, None),
    ("POST", "/api/state/queue/clear", {}, None),
    ("GET", "/api/state/queue", None, None),
]


def test_a_new_queue_is_empty_its_own_and_kept_by_fcc():
    page = _Page()
    conftest.own_the_queue(page)
    status, body, headers = page.send("GET", "/api/state/queue")
    assert (status, body) == (200, [])
    assert headers["X-FCC-Queue-Kept"] == "yes"
    assert _n(headers["X-FCC-Queue-Rev"]) == 0
    assert headers["X-FCC-Queue-Rev"].startswith("test-")


def test_each_change_is_answered_as_fccs_own_routes_answer_it(client, store):
    """Step by step against the real routes: add (a label twice, things that aren't labels,
    a filament's float id), remove (keys it doesn't hold, keys that aren't text), the 400s,
    an older page's whole list, and clear (twice: each is a change)."""
    page = _Page()
    conftest.own_the_queue(page)
    for i, (method, path, body, raw) in enumerate(STEPS):
        real = _real(client, method, path, body, raw)
        mine = page.send(method, path, body, raw)
        assert mine is not None, (i, path)
        _same(real, mine, (i, method, path))


# Group 70c: a location's 🖨️ presses and its set's − and +, over a fixed tree of places.
SET_ROWS = [
    {"LocationID": "ROOM-1", "Name": "Room", "Type": "Room", "parent_id": None},
    {"LocationID": "SHELF-1", "Name": "Shelf", "Type": "Wall Shelf", "parent_id": "ROOM-1"},
    {"LocationID": "SHELF-1-S1", "Name": "Top", "Type": "Section", "parent_id": "SHELF-1"},
    {"LocationID": "SHELF-1-S2", "Name": "Bottom", "Type": "Section", "parent_id": "SHELF-1"},
    {"LocationID": "BOX-1", "Name": "Box", "Type": "Dryer Box", "Max Spools": "2", "parent_id": "SHELF-1-S1"},
]

SET_STEPS = [
    ("POST", "/api/state/queue/add", {"items": [{"id": "BOX-1", "type": "location", "display": "Box",
                                                 "mode": "label"}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "BOX-1", "type": "location", "mode": "label"}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "BOX-1", "type": "location", "mode": "set"}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "BOX-1", "type": "location", "mode": "set"}]}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "slot:BOX-1:2", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "add": -1}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "location:ROOM-1", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "location:ROOM-1", "add": -5}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "slot:BOX-1:9", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "copies": 2}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "slot:BOX-1:1", "copies": 2}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "nope", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "slot:BOX-1:1", "add": 11}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:SHELF-1", "member": "location:SHELF-1", "add": 1}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "SHELF-1", "type": "location", "display": "Shelf",
                                                 "mode": "set"}, {"id": 57, "type": "spool"}]}, None),
    ("GET", "/api/state/queue/sets", None, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "SHELF-1", "type": "location", "mode": "bogus"}]}, None),
    # Group 70d: a place's window's plan added whole, and its counts set at once.
    ("POST", "/api/state/queue/add", {"items": [{"id": "SHELF-1", "type": "location", "display": "Shelf",
                                                 "mode": "set", "counts": {"location:SHELF-1-S1": 2}}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "SHELF-1-S2", "type": "location", "display": "Bottom",
                                                 "mode": "set", "counts": {"location:SHELF-1-S2": 2}},
                                                {"id": 58, "type": "spool"}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "SHELF-1-S1", "type": "location", "mode": "set",
                                                 "counts": {"location:SHELF-1-S1": 0, "location:BOX-1": 0,
                                                            "slot:BOX-1:1": 0, "slot:BOX-1:2": 0}}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "NOPE-1", "type": "location", "mode": "set",
                                                 "counts": {}}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "SHELF-1-S1", "type": "location", "mode": "set",
                                                 "counts": {"location:BOX-1": 11}}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "SHELF-1-S1", "type": "location", "mode": "label",
                                                 "counts": {}}]}, None),
    ("POST", "/api/state/queue/counts", {"key": "location:SHELF-1-S2", "counts": {"location:SHELF-1-S2": 0,
                                                                                  "location:SHELF-1": 1}}, None),
    ("POST", "/api/state/queue/counts", {"key": "location:SHELF-1-S2", "counts": {"location:SHELF-1-S2": 0}}, None),
    ("POST", "/api/state/queue/counts", {"key": "location:NOPE-1", "counts": {"location:NOPE-1": 1}}, None),
    ("POST", "/api/state/queue/counts", {"key": "spool:58", "counts": {"x": 1}}, None),
    ("POST", "/api/state/queue/counts", {"key": "location:SHELF-1-S2", "counts": {}}, None),
    ("POST", "/api/state/queue/counts", {"key": "location:SHELF-1-S2", "counts": {"location:SHELF-1-S2": True}}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "ROOM-1", "type": "location", "display": "Room",
                                                 "counts": {"location:ROOM-1": 4}}]}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:ROOM-1", "add": 1}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:ROOM-1", "member": "location:ROOM-1", "add": 1}, None),
    ("GET", "/api/state/queue", None, None),
    ("UNREAD", True),
    ("GET", "/api/state/queue/sets", None, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "BOX-1", "type": "location", "mode": "label"}]}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "BOX-1", "type": "location", "mode": "set"}]}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:BOX-1", "member": "slot:BOX-1:1", "add": 1}, None),
    ("POST", "/api/state/queue/add", {"items": [{"id": "ROOM-1", "type": "location", "mode": "set",
                                                 "counts": {}}]}, None),
    ("POST", "/api/state/queue/counts", {"key": "location:SHELF-1-S2", "counts": {"location:SHELF-1-S2": 1}}, None),
    ("UNREAD", False),
    # A place the queue holds that the locations file doesn't (deleted since; an older page's
    # add takes any place): its counts and its − / + say so, not "not in the print queue".
    ("POST", "/api/state/queue/add", {"items": [{"id": "OLD-1", "type": "location", "display": "Old"}]}, None),
    ("POST", "/api/state/queue/counts", {"key": "location:OLD-1", "counts": {"location:OLD-1": 1}}, None),
    ("POST", "/api/state/queue/copies", {"key": "location:OLD-1", "member": "location:OLD-1", "add": 1}, None),
    ("POST", "/api/state/queue/remove", {"keys": ["location:OLD-1"]}, None),
    ("POST", "/api/state/queue/remove", {"keys": ["location:BOX-1"]}, None),
    ("GET", "/api/state/queue/sets", None, None),
]


def test_location_sets_are_answered_as_fccs_own_routes_answer_them(client, store, monkeypatch):
    """Group 70c: a location's presses (its own label, then its set), the − and + on one label
    of its set (its own, a slot, one of the places above it), the refusals, an older page's
    location (no mode) stepped, and the locations file unread, step by step against the real
    routes: status, body (the queue's `sets` included) and revision."""
    import label_sets
    unread = {"on": False}

    def fake_read():
        if unread["on"]:
            raise label_sets.Unread(label_sets.UNREAD_WORDS)
        return label_sets.Tree(SET_ROWS), (frozenset({"Wall Shelf"}), False)

    monkeypatch.setattr(label_sets, "read", fake_read)
    page = _Page()
    conftest.own_the_queue(page)
    for i, step in enumerate(SET_STEPS):
        if step[0] == "UNREAD":
            unread["on"] = step[1]
            continue
        method, path, body, raw = step
        real = _real(client, method, path, body, raw)
        mine = page.send(method, path, body, raw)
        assert mine is not None, (i, path)
        _same(real, mine, (i, method, path))
    # The steps did what they say: BOX-1's set left the queue, SHELF-1's and ROOM-1's are in it,
    # and SHELF-1-S2's (Group 70d: its window's plan, then its counts set at once).
    status, body, _h = page.send("GET", "/api/state/queue/sets")
    assert status == 200 and sorted(body["sets"]) == ["ROOM-1", "SHELF-1", "SHELF-1-S2"]
    s2 = {m["key"]: m["count"] for m in body["sets"]["SHELF-1-S2"]["members"]}
    assert s2["location:SHELF-1-S2"] == 0 and s2["location:SHELF-1"] == 1
    shelf = {m["key"]: m["count"] for m in body["sets"]["SHELF-1"]["members"]}
    assert shelf["location:SHELF-1"] == 0          # a Wall Shelf is left out of a set
    assert shelf["location:SHELF-1-S1"] == shelf["location:SHELF-1-S2"] == 1
    assert shelf["location:BOX-1"] == shelf["slot:BOX-1:1"] == shelf["slot:BOX-1:2"] == 1
    assert shelf["location:ROOM-1"] == 0           # the place it sits in starts at ×0
    room = {m["key"]: m["count"] for m in body["sets"]["ROOM-1"]["members"]}
    assert room["location:ROOM-1"] == 3            # an older page's label, its copies 2, then +1


def test_a_queue_can_start_with_labels_in_it(client, store):
    page = _Page()
    held = conftest.own_the_queue(page, [{"id": 57, "type": "spool", "display": "#57"},
                                         {"id": 57, "type": "spool"}, {"id": None}])
    assert held["queue"] == [{"id": 57, "type": "spool", "display": "#57"}]
    status, body, headers = page.send("GET", "/api/state/queue")
    assert body == [{"id": 57, "type": "spool", "display": "#57"}]
    assert _n(headers["X-FCC-Queue-Rev"]) == 0
    status, body, _h = page.send("POST", "/api/state/queue/add", {"items": [{"id": 57}]})
    assert body["already"] == ["spool:57"] and body["added"] == []


def test_two_contexts_never_share_a_queue_and_dev_is_never_asked():
    one, two = _Page(), _Page()
    conftest.own_the_queue(one)
    conftest.own_the_queue(two)
    one.send("POST", "/api/state/queue/add", {"items": [{"id": 57, "type": "spool", "display": "#57"}]})
    assert one.send("GET", "/api/state/queue")[1] == [{"id": 57, "type": "spool", "display": "#57"}]
    assert two.send("GET", "/api/state/queue")[1] == []
    # A request no queue route takes goes on (here, to nothing): the send, the buffer.
    assert one.send("POST", "/api/print_batch_csv", {"mode": "spool"}) is None
    assert one.send("GET", "/api/state/queue/add") is None


class _Item:
    def __init__(self, shared):
        self.shared = shared

    def get_closest_marker(self, name):
        return object() if (name == "shared_buffer" and self.shared) else None


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("as_page", [False, True])
def test_every_context_owns_a_queue_at_its_birth(monkeypatch, shared, as_page):
    """Browser.new_context, Browser.new_page and launch_persistent_context give what they make
    a queue of its own, in a shared_buffer test too (it means dev's scan buffer, never dev's
    queue), and outside a test."""
    made = _Page()

    def make(_self, *_a, **_k):
        return made

    monkeypatch.setattr(conftest, "_BUFFER_TEST", [_Item(shared)])
    out = conftest._own_at_birth(make, as_page)(object())
    assert out is made
    patterns = made.patterns()
    assert "**/api/state/queue" in patterns and "**/api/state/queue/*" in patterns
    assert ("**/api/state/buffer" in patterns) is (not shared)
    assert made.send("GET", "/api/state/queue")[1] == []
    monkeypatch.setattr(conftest, "_BUFFER_TEST", [None])
    other = _Page()
    conftest._own_at_birth(lambda _s: other, False)(object())
    assert "**/api/state/queue" in other.patterns()
