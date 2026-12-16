"""Group 70b (D1): one Pillow and one freetype-py everywhere.

FCC draws the labels it prints with Pillow and freetype-py, and two versions can draw a
letter a dot differently, so the host's tests, dev's image and prod's app install the
same pinned versions: inventory-hub/requirements.txt (dev's Dockerfile installs it, and
prod's TrueNAS Command does once it is edited at the release that brings the file) and
the repo root's requirements-dev.txt (the host's tests) pin both, exactly and alike.

Red when either file leaves one unpinned or pins it differently, when dev's Dockerfile
stops installing requirements.txt (or installs a library by hand beside it) or leaves
Python 3.11, and when this PC's Python has other versions than the pins (install
requirements-dev.txt with the Python that runs pytest).
"""
import importlib.metadata
import os
import re

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT = os.path.dirname(HUB)
PINNED = ("pillow", "freetype-py")


def _pins(path):
    pins = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            m = re.match(r"(?i)^(pillow|freetype-py)\s*(==|>=|<=|~=|!=|>|<)?\s*(\S*)$", line)
            if m:
                pins[m.group(1).lower()] = ((m.group(2) or ""), m.group(3))
    return pins


def test_pillow_and_freetype_py_are_pinned_exactly_and_alike_for_the_tests_dev_and_prod():
    run = _pins(os.path.join(HUB, "requirements.txt"))
    dev = _pins(os.path.join(ROOT, "requirements-dev.txt"))
    assert set(run) == set(PINNED), (
        "inventory-hub/requirements.txt must list Pillow and freetype-py, which draw the labels")
    for name, (op, version) in run.items():
        assert op == "==" and version, (
            f"inventory-hub/requirements.txt must pin {name} exactly (==), so dev and prod "
            f"draw every label alike")
    assert dev == run, (
        "requirements-dev.txt must pin Pillow and freetype-py exactly as "
        "inventory-hub/requirements.txt does, so the tests draw what dev and prod draw")


def test_devs_image_runs_python_3_11_and_installs_requirements_txt():
    with open(os.path.join(HUB, "Dockerfile"), encoding="utf-8") as f:
        text = f.read()
    assert re.search(r"^FROM python:3\.11-slim\s*$", text, re.M), (
        "dev's image runs python:3.11-slim, as prod's TrueNAS app does")
    assert "pip install --no-cache-dir -r requirements.txt" in text, (
        "dev's image installs its libraries from requirements.txt, the file prod installs from")
    installs = re.findall(r"pip install[^\n]*", text)
    assert installs == ["pip install --no-cache-dir -r requirements.txt"], (
        "dev's image installs nothing by hand beside requirements.txt: a library goes in "
        "that file, so prod gets it too")


def test_this_pcs_python_has_the_pinned_versions():
    run = _pins(os.path.join(HUB, "requirements.txt"))
    for name in PINNED:
        want = run[name][1]
        try:
            have = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            have = None
        assert have == want, (
            f"this Python has {name} {have}, and FCC pins {want}: install "
            f"requirements-dev.txt with the Python that runs pytest "
            f"(on Derek's PC: \"C:/Python314/python.exe\" -m pip install -r requirements-dev.txt)")
