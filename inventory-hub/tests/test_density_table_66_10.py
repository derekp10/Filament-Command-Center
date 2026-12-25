"""Group 66.10 (Derek, 2026-12-05, call 3 (b)): one density table, by material.

Prusament's spool page gives no density, and a filament typed in by hand has none until
someone types it. FCC guessed from three copies of a rule: the Prusament reader's (PETG
1.27, ABS 1.04, else 1.24, by the exact material, so "PETG CF" got PLA's 1.24 and PETG
Tungsten 75%, 4.0 g/cm³, got 1.27), the wizard's (its own list, run on every key typed in
Material, over a density the person had typed: "PVA" matched its nylon rule first), and
1.24 as a stand-in at Save. Now one table (density_table.py, from SpoolmanDB's lists read
on 2026-12-05) and one lookup, which the page holds a copy of (inv_wizard.js, between
`// @fcc-density-table:begin` and `:end`), pinned equal here: the table as JSON, and the
lookup by running both over the same materials.

A page with no material leaves the material blank (it was "Unknown", which the wizard put
in the Material box and Save sent as the filament's material).

Base proof: on 6fa6deb0 density_table.py doesn't exist (every test errors), the reader
gives PETG Tungsten 75% 1.27 and a page with no material "Unknown", and inv_wizard.js has
no @fcc-density-table block.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import external_parsers  # noqa: E402
from test_core1_return_ejectall_js import NODE  # noqa: E402

HUB = Path(__file__).resolve().parent.parent
WIZARD_JS = HUB / "static" / "js" / "modules" / "inv_wizard.js"
BEGIN = "// @fcc-density-table:begin"
END = "// @fcc-density-table:end"

needs_node = pytest.mark.skipif(NODE is None, reason=(
    "node is not on PATH: the density table's page check (test_density_table_66_10.py: the page's "
    "lookup against the backend's) did NOT run. Install Node.js (see CLAUDE.md Testing), or set "
    "FCC_REQUIRE_NODE=1 to fail instead of skipping."))


def _table():
    import density_table
    return density_table


# (material, product name, Prusament's own figures?) -> (density, row, unknown words)
EXPECTED = [
    (("PLA", "", False), (1.24, "PLA", [])),
    (("PETG", "", True), (1.27, "PETG", [])),
    # A Prusament line whose density differs from its material's, named in the product name
    # (the page's material can be the base alone) or in the material.
    (("PETG", "Prusament PETG Tungsten 75% Grey 1kg", True), (4.0, "TUNGSTEN", [])),
    (("PETG Tungsten 75%", "", True), (4.0, "TUNGSTEN", [])),
    (("PETG Magnetite 40%", "", True), (1.82, "MAGNETITE", [])),
    (("PC Blend Carbon Fiber", "Prusament PC Blend Carbon Fiber Space Grade 800g", True),
     (1.21, "SPACE GRADE", ["Blend"])),
    (("ASA", "", True), (1.07, "ASA", [])),
    (("ABS", "", False), (1.06, "ABS", [])),
    # A filler, written any of the usual ways.
    (("PETG-CF", "", True), (1.27, "PETG-CF", [])),
    (("PETG CF", "", False), (1.26, "PETG-CF", [])),
    (("PETG Carbon Fiber", "", False), (1.26, "PETG-CF", [])),
    (("PC", "", True), (1.22, "PC", [])),
    (("PC", "", False), (1.2, "PC", [])),
    (("PC-CF", "", False), (1.36, "PC-CF", [])),
    (("PC-CF", "", True), (1.22, "PC-CF", [])),
    (("PC+ABS", "", False), (1.14, "PC-ABS", [])),
    (("PA6", "", False), (1.1, "PA", [])),
    (("Nylon", "", False), (1.1, "PA", [])),
    (("PA6-CF", "", False), (1.17, "PA-CF", [])),
    (("PA11 CF", "", True), (1.11, "PA11-CF", [])),
    (("PA11", "", False), (1.1, "PA", [])),
    (("PA12", "", False), (1.01, "PA12", [])),
    (("TPU", "", False), (1.2, "TPU", [])),
    (("TPU 95A", "", True), (1.23, "TPU-95A", [])),
    (("TPU-95A", "", False), (1.22, "TPU-95A", [])),
    (("TPU 90A", "", False), (1.2, "TPU", ["90A"])),       # no figure for 90A: TPU's, and it says so
    (("Flex", "", False), (1.2, "TPU", [])),
    (("PVA", "", False), (1.22, "PVA", [])),              # was 1.14: the old page rule read "PVA" as nylon
    (("PVB", "", True), (1.1, "PVB", [])),
    (("PEI", "", True), (1.27, "PEI", [])),
    (("PP", "", False), (0.89, "PP", [])),
    (("PP-CF", "", True), (0.91, "PP-CF", [])),
    (("PCTG", "", False), (1.24, "PCTG", [])),           # never PC's
    (("HIPS", "", False), (1.04, "HIPS", [])),
    (("PET", "", False), (1.27, "PETG", [])),
    (("WOOD", "", True), (1.2, "WOOD", [])),
    (("pla+", "", False), (1.24, "PLA", [])),
    (("PLA Blend", "", True), (1.24, "PLA", ["Blend"])),
    (("PETG Recycled", "", True), (1.27, "PETG", ["Recycled"])),
    (("ABS-CF", "", False), (1.06, "ABS", ["CF"])),       # no ABS-CF row: ABS's, and the CF is named
    (("Greentec", "", False), (1.24, None, ["Greentec"])),
    (("", "", False), (1.24, None, [])),
    ((None, None, False), (1.24, None, [])),
]


@pytest.mark.parametrize("args, want", EXPECTED, ids=[f"{a[0]!r}|{a[1]!r}|{a[2]}" for a, _w in EXPECTED])
def test_the_lookup_gives_the_tables_figure(args, want):
    material, name, prusament = args
    got = _table().density_for(material, name=name, prusament=prusament)
    assert (got["density"], got["row"], got["unknown"]) == want, got


def test_every_row_is_a_figure_a_person_can_believe():
    t = _table().TABLE
    assert t["default"] == 1.24
    for key, (usual, prusament) in t["rows"].items():
        assert 0.5 < usual < 5, key
        assert prusament is None or 0.5 < prusament < 5, key
    for phrase, fig in t["lines"]:
        assert phrase == phrase.upper() and 0.5 < fig < 5, phrase


def _page_block() -> str:
    src = WIZARD_JS.read_text(encoding="utf-8")
    assert src.count(BEGIN) == 1 and src.count(END) == 1, (
        f"inv_wizard.js must hold exactly one {BEGIN} ... {END} block: the page's copy of "
        "density_table.py (its table and its lookup).")
    return src[src.index(BEGIN):src.index(END)]


def test_the_pages_table_is_the_backends():
    block = _page_block()
    m = re.search(r"window\.FCC_DENSITY_TABLE\s*=\s*Object\.freeze\((\{.*?\})\);", block, re.DOTALL)
    assert m, "the @fcc-density-table block must set `window.FCC_DENSITY_TABLE = Object.freeze({...});` (JSON)"
    assert json.loads(m.group(1)) == _table().TABLE, (
        "inv_wizard.js's FCC_DENSITY_TABLE isn't density_table.TABLE: the page and the Prusament reader "
        "would fill different densities. Change both together.")


CROSS_CHECK = [args for args, _w in EXPECTED] + [
    ("PETG Tungsten", "", False), ("Prusament PETG", "", True), ("PLA Silk Galaxy", "", False),
    ("TPE", "", False), ("TPE 85A", "", False), ("pa612", "", False), ("Polycarbonate", "", False),
    ("PA6 Glass Fiber", "", False), ("PP GF", "", True), ("PLA-CF", "", False), ("ASA CF", "", False),
    ("PETG GF", "", False), ("PC Blend", "", True), ("PLA Wood", "", True), ("PA12 CF", "", False),
    ("glass", "", False), ("carbon fibre petg", "", False), ("1010", "", False),
    ("PETG", "Prusament PETG Magnetite 40% Grey 1kg", True), ("PLA", "Space Grade", False),
]


@needs_node
def test_the_pages_lookup_is_the_backends(tmp_path):
    script = tmp_path / "density.js"
    script.write_text(
        "const window = {};\n" + _page_block() + "\n"
        + "const cases = " + json.dumps(CROSS_CHECK) + ";\n"
        + "console.log(JSON.stringify(cases.map(([m, n, p]) => window.fccDensityFor(m, {name: n, prusament: p}))));\n",
        encoding="utf-8")
    proc = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    page = json.loads(proc.stdout.strip().splitlines()[-1])
    for (m, n, p), got in zip(CROSS_CHECK, page):
        want = _table().density_for(m, name=n, prusament=p)
        assert got == want, f"{(m, n, p)!r}: the page says {got}, the backend {want}"


def _read(blob):
    page = Mock(ok=True, text="<script>var spoolData = '" + json.dumps(blob) + "';</script>")
    with patch.object(external_parsers.requests, "get", return_value=page):
        [res] = external_parsers.PrusamentParser.search("https://prusament.com/spool/17644/3a4e6aaccb")
    return res


def _blob(**fil):
    return {"ff_goods_id": 17644, "weight": 1000, "spool_weight": 193,
            "filament": {"color_rgb": "#808080", "he_min": 240, "he_max": 260, "hb_min": 80, "hb_max": 90, **fil}}


def test_the_reader_finds_a_line_in_the_product_name():
    res = _read(_blob(material="PETG", name="Prusament PETG Tungsten 75% Grey 1kg", color_name="Grey"))
    assert res["density"] == 4.0, res
    assert res["density_source"] == "fcc_table", res


def test_the_reader_uses_prusaments_own_figure():
    assert _read(_blob(material="PC CF", name="Prusament PC Blend Carbon Fiber Black 800g",
                       color_name="Black"))["density"] == 1.22
    assert _read(_blob(material="ASA", name="Prusament ASA Galaxy Black 850g",
                       color_name="Galaxy Black"))["density"] == 1.07


def test_a_page_with_no_material_leaves_it_blank():
    res = _read(_blob(name="Prusament Something 1kg", color_name="Something"))
    assert res["material"] == "", res
    assert res["density"] == 1.24, res
