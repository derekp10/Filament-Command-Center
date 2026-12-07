"""One table of filament densities by material (Group 66.10; Derek, 2026-12-05, call 3 (b)).

Prusament's spool page gives no density, and a filament typed in by hand has none until
someone types it. FCC used to guess from three copies of a rule: the Prusament reader's
(PETG 1.27, ABS 1.04, else 1.24, by the exact material), the wizard's (its own list, run
on every key typed in Material, over a density the person had typed), and 1.24 as a
stand-in at Save. This is the one table, from SpoolmanDB (dev Spoolman's copy of its
external list, read 2026-12-05): each material's usual density across the brands it lists
(the median), and Prusament's own figure where Prusament makes that material, by line where
a line differs (PETG Tungsten 75% is 4.0, PETG Magnetite 40% 1.82, PC Blend Carbon Fiber
Space Grade 1.21).

The page holds the same table and the same lookup (inv_wizard.js, between
`// @fcc-density-table:begin` and `:end`), pinned equal by
tests/test_density_table_66_10.py. Change both together.

density_for(material, name='', prusament=False) -> {"density", "row", "unknown"}:
  - a line's words anywhere in the material or the product name (TUNGSTEN, ...): its figure;
  - else the material's type (its first word that names one: PLA, PETG, PA6, ...), with its
    filler (CF / GF, or Carbon Fiber / Glass Fiber) and a TPU's Shore hardness (95A) when
    the table has that row, else the type's family's (PA6-CF: PA-CF), else the type's own
    row, else its family's;
  - else the default (PLA's).
  `prusament` picks Prusament's own figure where the row has one. `row` is the row used,
  or None for the default. `unknown` lists the material's words the figure didn't use (not
  its type, a filler or hardness its row used, a line's words or a percentage right after
  them), as written: the page calls the figure a guess when one of them isn't one of the
  person's tags ("PETG Recycled": PETG's figure, "Recycled" unknown).
"""
from __future__ import annotations

import re

TABLE = {
    "default": 1.24,
    # key: [the usual figure across the brands SpoolmanDB lists, Prusament's own or None]
    "rows": {
        "PLA": [1.24, 1.24],
        "PLA-CF": [1.24, None],
        "PETG": [1.27, 1.27],
        "PETG-CF": [1.26, 1.27],
        "PETG-GF": [1.27, None],
        "PCTG": [1.24, None],
        "ABS": [1.06, None],
        "ASA": [1.07, 1.07],
        "ASA-CF": [1.11, None],
        "HIPS": [1.04, None],
        "TPU": [1.2, None],
        "TPU-95A": [1.22, 1.23],
        "TPE": [1.24, None],
        "PC": [1.2, 1.22],
        "PC-CF": [1.36, 1.22],
        "PC-ABS": [1.14, None],
        "PA": [1.1, None],
        "PA-CF": [1.17, None],
        "PA-GF": [1.22, None],
        "PA11-CF": [1.03, 1.11],
        "PA12": [1.01, None],
        "PVA": [1.22, None],
        "PVB": [1.1, 1.1],
        "PEI": [1.27, 1.27],
        "PP": [0.89, None],
        "PP-CF": [0.9, 0.91],
        "PP-GF": [1.05, 1.05],
        "WOOD": [1.23, 1.2],
    },
    # A Prusament line whose density isn't its material's: the words that name it, its figure.
    "lines": [["TUNGSTEN", 4.0], ["MAGNETITE", 1.82], ["SPACE GRADE", 1.21]],
    # The words that name a type, in the material.
    "types": ["PLA", "PETG", "PCTG", "ABS", "ASA", "HIPS", "TPU", "TPE", "PVA", "PVB", "PEI", "PC",
              "PA", "PA6", "PA66", "PA612", "PA11", "PA12", "PP", "WOOD"],
    # Other names of a type.
    "same": {"PET": "PETG", "NYLON": "PA", "FLEX": "TPU", "POLYCARBONATE": "PC"},
    # A type whose row is its family's when it has none of its own.
    "family": {"PA6": "PA", "PA66": "PA", "PA612": "PA", "PA11": "PA", "PA12": "PA"},
    # A filler's words (CARBON and GLASS take a FIBER or FIBRE after them).
    "fillers": {"CF": "CF", "GF": "GF", "CARBON": "CF", "GLASS": "GF"},
    "fiber_words": ["FIBER", "FIBRE"],
    # The types a Shore hardness (95A, 64D) is read for.
    "hardness_types": ["TPU", "TPE"],
}

_WORD = re.compile(r"[A-Za-z0-9%]+")
_HARDNESS = re.compile(r"^[0-9]{2,3}[AD]$")


def _words(text):
    return _WORD.findall(str(text or ""))


def _find(words_up, seq):
    """Where the word sequence `seq` starts in `words_up`, or -1."""
    n = len(seq)
    for i in range(len(words_up) - n + 1):
        if words_up[i:i + n] == seq:
            return i
    return -1


def _figure(row, prusament):
    usual, own = TABLE["rows"][row]
    return own if (prusament and own is not None) else usual


def density_for(material, name="", prusament=False):
    t = TABLE
    words = _words(material)
    up = [w.upper() for w in words]
    used = [False] * len(words)

    # A line's words, in the material or else in the product name.
    line = None
    name_up = [w.upper() for w in _words(name)]
    for phrase, fig in t["lines"]:
        seq = phrase.split(" ")
        at = _find(up, seq)
        if at >= 0:
            for k in range(at, at + len(seq)):
                used[k] = True
            after = at + len(seq)
            if after < len(up) and up[after].endswith("%"):
                used[after] = True
            line = (phrase, fig)
            break
        if _find(name_up, seq) >= 0:
            line = (phrase, fig)
            break

    # The type: the material's first word that names one.
    base = base_at = None
    for i, w in enumerate(up):
        w2 = t["same"].get(w, w)
        if not used[i] and w2 in t["types"]:
            base, base_at = w2, i
            break

    # Its filler, and a hardness.
    fill, fill_at = None, []
    for i, w in enumerate(up):
        f = t["fillers"].get(w)
        if used[i] or i == base_at or not f:
            continue
        fill, fill_at = f, [i]
        if w in ("CARBON", "GLASS") and i + 1 < len(up) and up[i + 1] in t["fiber_words"]:
            fill_at.append(i + 1)
        break
    hard, hard_at = None, None
    if base in t["hardness_types"]:
        for i, w in enumerate(up):
            if not used[i] and i != base_at and i not in fill_at and _HARDNESS.match(w):
                hard, hard_at = w, i
                break
    abs_at = None
    if base == "PC":
        for i, w in enumerate(up):
            if not used[i] and i != base_at and w == "ABS":
                abs_at = i
                break

    if line is not None:
        row, density = line[0], line[1]
        for i in ([base_at] if base_at is not None else []) + fill_at:
            used[i] = True
    elif base is not None:
        family = t["family"].get(base, base)
        tries = []
        if abs_at is not None:
            tries.append(("PC-ABS", [abs_at]))
        if fill:
            tries += [(f"{base}-{fill}", fill_at), (f"{family}-{fill}", fill_at)]
        if hard:
            tries += [(f"{base}-{hard}", [hard_at]), (f"{family}-{hard}", [hard_at])]
        tries += [(base, []), (family, [])]
        row, extra = next(((k, e) for k, e in tries if k in t["rows"]), (None, []))
        if row is None:
            density = t["default"]
        else:
            density = _figure(row, prusament)
            used[base_at] = True
            for i in extra:
                used[i] = True
    else:
        row, density = None, t["default"]

    return {"density": density, "row": row, "unknown": [w for i, w in enumerate(words) if not used[i]]}
