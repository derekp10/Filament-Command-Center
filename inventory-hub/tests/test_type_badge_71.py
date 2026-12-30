"""A location Type's badge looks the same wherever it is drawn (Group 71.5; Derek, 2026-12-26).

The Locations list and a location's own window each coloured the badge by looking for words in
the Type, and the two lists differed: a Tool Head was grey and an MMU Slot red, a Room white in
the list and grey in its window, Unassigned dashed in one and white in the other, and a Type a
person made up took a color from a word in it ("MMU Buffer" red). The parent picker drew every
Type grey. window.typeBadgeLook (inv_core.js) holds one look a Type now, and a color a person
picked in Settings (the row's TypeColor, type_badges.py) goes before it.

The printer's purple is Derek's, softer than the one before ("a little aggressive"), and the
toolheads wear a dark shade of it: "I'd like the tool heads to still be the same color, but like
maybe an off shade of the same color, because right now they all just kind of like read as
printers".

Hermetic: the real modules and the window's real markup in `isolated_page`, so it runs under
--offline.
"""
from __future__ import annotations

import colorsys

import pytest

import locations_db
from conftest import check_contrast, contrast_offenders
from test_place_window_text_71 import _row, page61, window  # noqa: F401  (the fixtures)

HEADS = sorted(locations_db.TOOLHEAD_TYPES)
KNOWN = sorted(locations_db.KNOWN_TYPES)
OWN = ["MMU Buffer", "Toolbox", "Tool Cart", "Big Shelf", "Print Room", "constructor", "3D Rack", 'Parts <b title="x">Bin</b> & more']

# Bootstrap's badge, whose stylesheet isn't here.
BADGE = """.badge { display: inline-block; color: #fff; font-weight: 700; padding: .35em .65em; }
.text-dark { color: #212529 !important; } body { background: #111; }"""

# Each row's badge in the Locations list, in its own window's title and in the parent picker:
# its words, and how it is drawn.
DRAW = r"""async (rows) => {
    if (!document.getElementById('location-table')) document.body.insertAdjacentHTML('beforeend',
        '<table><tbody id="location-table"></tbody></table>');
    window._renderLocationsPayload(JSON.parse(JSON.stringify(rows)), { ok: true });    // it adds Unassigned to its list
    const said = (el) => {
        const s = getComputedStyle(el);
        return { type: el.textContent, fill: s.backgroundColor, ink: s.color, edge: `${s.borderTopWidth} ${s.borderTopStyle} ${s.borderTopColor}`,
            shadow: s.boxShadow };
    };
    document.getElementById('edit-original-id').value = '';
    document.getElementById('edit-id').value = 'A NEW ONE';
    window.openParentTreePicker();       // it asks FCC for the rows first
    for (let i = 0; i < 200 && !document.querySelector('.fcc-tp-node'); i += 1) await new Promise((r) => setTimeout(r, 10));
    const out = {};
    rows.forEach((row) => {
        const tr = [...document.querySelectorAll('#location-table tr[data-locid]')].find((t) => t.dataset.locid === row.LocationID);
        const node = [...document.querySelectorAll('.fcc-tp-node')].find((n) => n.dataset.tpVal === row.LocationID);
        window.updateManageTitle(row);
        out[row.LocationID] = [said(tr.querySelector('.col-type .badge')), said(document.querySelector('#manageTitle .badge'))]
            .concat(node ? [said(node.querySelector('.badge'))] : []);
    });
    document.querySelector('[data-tp="cancel"]').click();
    return out;
}"""


def _drawn(window, types, **more):  # noqa: F811
    """{type: [how it is drawn, wherever it is drawn]}, for one location of each Type."""
    window.add_style_tag(content=BADGE)
    rows = [_row(f"P-{i}", t, Occupancy="0/1", **more) for i, t in enumerate(types)]
    drawn = window.evaluate(DRAW, rows)
    return {t: drawn[f"P-{i}"] for i, t in enumerate(types)}


def _hls(css):
    r, g, b = (int(v) / 255 for v in css.split("(")[1].rstrip(")").split(",")[:3])
    return colorsys.rgb_to_hls(r, g, b)


def test_a_type_looks_the_same_wherever_its_badge_is_drawn(window):  # noqa: F811
    drawn = _drawn(window, KNOWN + OWN)
    for type_, looks in drawn.items():
        # The picker offers no list of FCC's own, nor a virtual room, as a parent.
        assert len(looks) == (2 if type_ in ("Virtual", "Unknown", "Virtual Room") else 3), (type_, looks)
        assert all(look == looks[0] for look in looks), (type_, looks)
        assert looks[0]["type"] == type_


def test_the_toolheads_wear_a_dark_shade_of_their_printers_purple(window):  # noqa: F811
    drawn = _drawn(window, ["Printer"] + HEADS)
    printer = drawn["Printer"][0]
    assert printer["fill"] == "rgb(111, 66, 193)" and printer["edge"] == "1px solid rgb(169, 142, 218)"
    heads = [drawn[t][0] for t in HEADS]
    assert len(heads) == 3 and all(dict(h, type="") == dict(heads[0], type="") for h in heads), heads
    assert heads[0]["fill"] == "rgb(61, 44, 102)" and heads[0]["edge"] == "1px solid rgb(143, 116, 204)"
    (hue_p, light_p, _), (hue_h, light_h, _) = _hls(printer["fill"]), _hls(heads[0]["fill"])
    assert abs(hue_p - hue_h) < 0.02 and light_h < light_p * 0.6     # one color, another shade


@pytest.mark.parametrize("type_", OWN + ["Sliding Drawer", "Spoolman Native"])
def test_a_type_fcc_has_no_color_for_is_grey(window, type_):  # noqa: F811
    """A word in a person's own Type says nothing: "MMU Buffer" is no MMU Slot."""
    assert _drawn(window, [type_])[type_][0]["fill"] == "rgb(108, 117, 125)"


def test_the_colors_other_types_had_in_the_list_stay(window):  # noqa: F811
    drawn = _drawn(window, ["Dryer Box", "Storage", "Room", "Virtual Room", "Wall Shelf", "Row", "Section", "Shelf", "Cart",
                            "Virtual", "Unknown"])
    assert {t: looks[0]["fill"] for t, looks in drawn.items()} == {
        "Dryer Box": "rgb(255, 193, 7)", "Storage": "rgb(13, 110, 253)", "Room": "rgb(248, 249, 250)",
        "Virtual Room": "rgb(248, 249, 250)", "Wall Shelf": "rgb(31, 90, 82)", "Row": "rgb(52, 80, 110)",
        "Section": "rgb(25, 135, 84)", "Shelf": "rgb(25, 135, 84)", "Cart": "rgb(13, 202, 240)",
        "Virtual": "rgba(0, 0, 0, 0)", "Unknown": "rgb(255, 193, 7)"}
    assert drawn["Virtual"][0]["edge"] == "2px dashed rgb(170, 170, 170)"


def test_a_picked_color_goes_before_the_types_own(window):  # noqa: F811
    drawn = _drawn(window, ["Room", "Tool Head", "3D Rack"], TypeColor="#14505e")
    for type_, looks in drawn.items():
        assert len(looks) == 3 and all(dict(look, type="") == dict(looks[0], type="") for look in looks)
        assert looks[0]["fill"] == "rgb(20, 80, 94)", (type_, looks[0])
        # Its words lean toward the color, off white, and the room's white glow is gone.
        assert looks[0]["ink"] == "rgb(213, 224, 226)" and "255, 255, 255" not in looks[0]["shadow"]


@pytest.mark.parametrize("bad", ["", None, "red", "#12", "#6b4f12; background:url(x)", "\"><b>", 5, {}])
def test_a_color_that_is_no_color_is_no_pick(window, bad):  # noqa: F811
    looks = _drawn(window, ["Cart"], TypeColor=bad)["Cart"]
    assert all(look["fill"] == "rgb(13, 202, 240)" for look in looks), looks


def test_the_list_draws_a_picked_color_at_the_next_read(window):  # noqa: F811
    """The list redraws only when its rows changed: a color picked in Settings is such a change."""
    _drawn(window, ["Cart"])
    seen = []
    for more in ({}, {"TypeColor": "#6b4f12"}, {}):
        window.evaluate("(row) => window._renderLocationsPayload([row], { ok: true })", _row("P-0", "Cart", Occupancy="0/1", **more))
        seen.append(window.evaluate("""() => getComputedStyle([...document.querySelectorAll('#location-table tr[data-locid]')]
            .find((t) => t.dataset.locid === 'P-0').querySelector('.col-type .badge')).backgroundColor"""))
    assert seen == ["rgb(13, 202, 240)", "rgb(107, 79, 18)", "rgb(13, 202, 240)"]


def test_every_badge_is_readable(window):  # noqa: F811
    _drawn(window, KNOWN + OWN)
    # Only the badges: the buttons beside them have no Bootstrap here.
    window.evaluate("() => document.querySelectorAll('#location-table td:not(.col-type)').forEach((td) => td.remove())")
    check_contrast(window.locator("#location-table"))


def test_any_color_a_person_can_pick_gives_a_readable_badge(window):  # noqa: F811
    """A grid of the whole color box, the hardest mid greys and blues among them."""
    steps = ("00", "33", "55", "77", "99", "bb", "ff")
    window.add_style_tag(content=BADGE)
    window.evaluate("""(colors) => document.body.insertAdjacentHTML('beforeend', '<div id="grid">'
        + colors.map((c) => window.typeBadgeHtml('Cart', c)).join('') + '</div>')""",
                    [f"#{r}{g}{b}" for r in steps for g in steps for b in steps] + ["#767676", "#777777", "#757575"])
    assert window.locator("#grid .badge").count() == 7 ** 3 + 3
    assert contrast_offenders(window.locator("#grid")) == []


def test_move_all_stays_off_a_head_and_a_printer(window):  # noqa: F811
    """The title's Move all button read the Type through the old colors' own variable."""
    seen = window.evaluate("""(types) => types.map((t) => {
        window.updateManageTitle({ LocationID: 'P', Name: 'P', Type: t, 'Max Spools': '4', Occupancy: '1/4' });
        return document.getElementById('manageTitle').textContent.includes('Move all'); })""", ["Shelf", "Printer"] + HEADS)
    assert seen == [True] + [False] * 4
