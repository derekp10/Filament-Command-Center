"""The contrast guard judges text against its COMPOSITED background.

2026-09-13 sweep triage, item 1. `assert_contrast` used to take the first
ancestor background with alpha > 0.01 and treat its RGB as solid. The
printer-status PRINTING chip (#4ade80 text on rgba(16,185,129,0.18)) therefore
scored 1.46:1, although over the black dashboard it renders at ~9.7:1, so both
test_contrast_guard printer-status tests went red whenever a sweep overlapped a
real print. PAUSED, ATTENTION and IDLE were false reds the same way; OFFLINE
was the only state that passed.

Hermetic, and it RUNS under --offline: `isolated_page` is a private chromium
with no route to any network, the markup comes from set_content, and the
real static/css/global.css is read from disk. Nothing reaches the container.

On the pre-fix guard: the chip test reports four chips (PRINTING 1.46, PAUSED
1.32, ATTENTION 1.36, IDLE 1.0), the stacking and default-ground tests report
the bare translucent colour as the background, and the mixed-root test also
flags the bright chip.

Group 45.3 (2026-10-13) composites the FOREGROUND the same way: translucent
text is painted onto its composited background before it is scored. Before
that, the faint-text test's 2.24:1 pair scored 18.36:1 and passed. The OFFLINE
chip's text went from alpha 0.45 (4.41:1 as painted) to 0.50 (5.28:1; filed as 5.29) with it.

Group 58's review reads a computed `filter: brightness(n)`. Before that a filter was
invisible to the guard: the audit tile's whole hover is one, so a brightness(40) tile,
white on white, scored as its unlit colours and passed. The cases here are each held
to the pixels Chromium paints, so the guard's model can't drift from the browser's.

Group 45.12 pins which elements the walker scores: never the root (a text-only
element is judged through its parent), and the children of a display: none
element too (so a big parent's offenders are filtered to the element meant).

Group 68.10 draws every ancestor as a group: its background, what it holds,
its filter functions in order, then its opacity. Before, an opacity was read
only to skip text under 0.05, and no filter function but brightness() at all,
so dimmed text and a filtered colour scored at full strength. Each new case is
held to the pixels Chromium paints too. Its first run on the container showed
two more rules were needed: a look is read as it will be once its transitions
and animations end (four tests had measured a window fading in, at opacity
0.44), and a disabled control's own dimming is left out, its colours still held
to the line (WCAG exempts an inactive control).
"""
from __future__ import annotations

import io
import os

import pytest
from PIL import Image

import conftest

GLOBAL_CSS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "static", "css", "global.css")
STATES = ("printing", "paused", "idle", "attention", "offline")


def _printer_status_widget_html() -> str:
    """The widget's expanded rows as inv_printer_status.js renders them
    (_renderRow + _renderStateBadge: the name, then the info line with the
    badge in its slot, 2026-10-24), plus the collapsed-strip chip variant."""
    rows = []
    for s in STATES:
        rows.append(f"""
          <div class="fcc-ps-row" data-printer="FCC Test {s}">
            <div class="fcc-ps-reorder-stack"></div>
            <div class="fcc-ps-name text-info fw-bold" title="FCC Test {s}">FCC Test {s}</div>
            <div class="fcc-ps-info">
              <span class="fcc-ps-state-slot"><span class="fcc-ps-state fcc-ps-state-{s}">{s.upper()}</span></span>
              <span class="fcc-ps-count"></span>
              <span class="fcc-ps-state fcc-ps-state-chip fcc-ps-state-{s}">{s.upper()}</span>
            </div>
            <div class="fcc-ps-toolheads"></div>
          </div>""")
    return (f'<div id="printer-status-widget" class="fcc-ps-widget">'
            f'<div class="fcc-ps-body">{"".join(rows)}</div></div>')


def test_translucent_printer_state_chips_pass_over_the_dark_dashboard(isolated_page, assert_contrast):
    page = isolated_page
    with open(GLOBAL_CSS, encoding="utf-8") as fh:
        css = fh.read()
    page.set_content(f"<style>{css}</style>{_printer_status_widget_html()}")

    # Preconditions: the real stylesheet applied, and the chips really are translucent tints.
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(0, 0, 0)"
    assert page.evaluate(
        "getComputedStyle(document.querySelector('.fcc-ps-state-printing')).backgroundColor"
    ) == "rgba(16, 185, 129, 0.18)"

    widget = page.locator("#printer-status-widget")
    offenders = conftest.contrast_offenders(widget)
    assert offenders == [], f"translucent chip tints were judged as solid colours: {offenders}"
    assert_contrast(widget)   # the fixture the E2E tests use agrees


def test_stacked_translucent_layers_composite_bottom_up_onto_the_nearest_opaque_ancestor(isolated_page):
    """white@0.5 over the opaque black panel = 127.5 grey; red@0.5 over that =
    (191.25, 63.75, 63.75). The white page beyond the black panel is hidden by it."""
    page = isolated_page
    page.set_content("""
      <style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="background: #ffffff; padding: 8px">
        <div style="background: #000000; padding: 8px">
          <div style="background: rgba(255, 255, 255, 0.5); padding: 8px">
            <div style="background: rgba(255, 0, 0, 0.5); padding: 8px">
              <span id="probe" style="color: rgb(191, 64, 64)">probe</span>
            </div>
          </div>
        </div>
      </div>""")
    offenders = conftest.contrast_offenders(page.locator("#root"))
    assert [o["id"] for o in offenders] == ["probe"], offenders
    assert offenders[0]["bg"] == "rgb(191, 64, 64)", offenders[0]
    assert offenders[0]["bgLayers"] == 2, offenders[0]
    assert offenders[0]["ratio"] == 1.0, offenders[0]


@pytest.mark.parametrize("html_bg, expected_bg", [
    ("transparent", "rgb(137, 137, 137)"),   # nothing opaque anywhere: default dark ground (18, 18, 18)
    ("#ffffff", "rgb(255, 255, 255)"),       # an opaque <html> background is the ground
])
def test_with_no_opaque_ancestor_the_ground_is_html_then_the_default_dark(isolated_page, html_bg, expected_bg):
    page = isolated_page
    page.set_content(f"""
      <style>html {{ background: {html_bg}; }} body {{ background: transparent; margin: 0; }}</style>
      <div id="root" style="background: rgba(255, 255, 255, 0.5); padding: 8px">
        <span id="probe" style="color: rgb(137, 137, 137)">probe</span>
      </div>""")
    offenders = conftest.contrast_offenders(page.locator("#root"))
    assert [o["id"] for o in offenders] == ["probe"], offenders
    assert offenders[0]["bg"] == expected_bg, offenders[0]


def test_genuinely_low_contrast_text_is_still_reported(isolated_page, assert_contrast):
    """Compositing must not hide real offenders, on an opaque or a tinted ground."""
    page = isolated_page
    page.set_content("""
      <style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="background: #222222; padding: 8px">
        <span id="dim-opaque" style="color: #444444">dim on the opaque panel</span>
        <span id="dim-tint" style="background: rgba(255, 255, 255, 0.1); color: #3a3a3a">dim on a tint</span>
        <span id="bright-tint" style="background: rgba(16, 185, 129, 0.18); color: #4ade80">bright on a tint</span>
      </div>""")
    root = page.locator("#root")
    offenders = conftest.contrast_offenders(root)
    assert sorted(o["id"] for o in offenders) == ["dim-opaque", "dim-tint"], offenders

    with pytest.raises(AssertionError) as exc:
        assert_contrast(root)
    msg = str(exc.value)
    assert "2 element(s)" in msg and "dim-opaque" in msg and "dim-tint" in msg, msg
    assert "composited from 1 translucent layer(s)" in msg, msg
    assert "bright-tint" not in msg, msg


def test_translucent_text_is_scored_as_painted_onto_its_background(isolated_page, assert_contrast):
    """Group 45.3. White text at 25% on a white 8% tint over black paints as
    rgb(79, 79, 79) on rgb(20, 20, 20): 2.24:1. Scored at full strength, as the
    guard used to, it read as 18.36:1 and passed."""
    page = isolated_page
    page.set_content("""
      <style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="background: rgba(255, 255, 255, 0.08); padding: 8px">
        <span id="faint" style="color: rgba(255, 255, 255, 0.25)">faint</span>
        <span id="solid" style="color: #ffffff">solid</span>
      </div>""")
    root = page.locator("#root")
    offenders = conftest.contrast_offenders(root)
    assert [o["id"] for o in offenders] == ["faint"], offenders
    faint = offenders[0]
    assert faint["ratio"] == 2.24, faint
    assert faint["fg"] == "rgb(79, 79, 79)" and faint["bg"] == "rgb(20, 20, 20)", faint
    assert faint["fgAlpha"] == 0.25, faint

    with pytest.raises(AssertionError) as exc:
        assert_contrast(root)
    assert "(text at alpha 0.25, as painted)" in str(exc.value), str(exc.value)


def test_a_text_only_element_is_scored_through_its_parent_never_as_the_root(isolated_page):
    """Group 45.12. The walker starts at the root's first descendant, so a
    text-only element passed as its own root is never scored, whatever its paint:
    Group 52's two read-notice checks passed their notice that way and judged
    nothing. Through its parent it is scored (at an impossible ratio it is
    listed), and #555 on #444 is reported at 1.31:1."""
    page = isolated_page
    page.set_content("""
      <style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="parent" style="background: #1a1a1a; padding: 8px">
        <div id="notice" style="background: #444444; color: #555555">Spoolman didn't answer</div>
      </div>""")
    notice, parent = page.locator("#notice"), page.locator("#parent")
    assert conftest.contrast_offenders(notice) == []
    assert conftest.contrast_offenders(notice, min_ratio=100) == [], "the root itself was scored"
    assert [o["id"] for o in conftest.contrast_offenders(parent, min_ratio=100)] == ["notice"]
    offenders = conftest.contrast_offenders(parent)
    assert [(o["id"], o["ratio"]) for o in offenders] == [("notice", 1.31)], offenders
    assert offenders[0]["fg"] == "rgb(85, 85, 85)" and offenders[0]["bg"] == "rgb(68, 68, 68)", offenders[0]


def test_a_hidden_elements_children_are_still_scored(isolated_page):
    """Why a big parent's offenders are filtered to the element meant (CLAUDE.md's
    contrast standing order): the walker skips an element that is display: none
    but still walks its children, whose own computed display isn't none, and the
    innerText of text that isn't drawn is its textContent. So text in a hidden
    view under the same parent is judged too."""
    page = isolated_page
    page.set_content("""
      <style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="parent" style="background: #1a1a1a; padding: 8px">
        <div id="shown" style="color: #ffffff">shown</div>
        <div id="hidden-view" style="display: none; color: #555555">hidden view
          <span id="hidden-child" style="color: #555555">hidden child</span>
        </div>
      </div>""")
    ids = [o["id"] for o in conftest.contrast_offenders(page.locator("#parent"))]
    assert ids == ["hidden-child"], ids


def test_the_offline_chip_passes_as_painted_and_stays_dimmer_than_idle(isolated_page):
    """The CSS half of 45.3: OFFLINE's text alpha 0.50 paints at 5.28:1 over
    the dashboard (0.45 was 4.41:1, under AA). It must stay the dimmest state."""
    page = isolated_page
    with open(GLOBAL_CSS, encoding="utf-8") as fh:
        css = fh.read()
    page.set_content(f"<style>{css}</style>{_printer_status_widget_html()}")
    alpha = page.evaluate("""() => {
        const a = s => parseFloat(getComputedStyle(document.querySelector('.fcc-ps-state-' + s))
                                  .color.split(',')[3]);
        return { offline: a('offline'), idle: a('idle') };
    }""")
    assert alpha == {"offline": 0.5, "idle": 0.6}, alpha
    widget = page.locator("#printer-status-widget")
    assert conftest.contrast_offenders(widget, min_ratio=5.25) == [], "OFFLINE paints under 5.28:1"
    assert [o["text"] for o in conftest.contrast_offenders(widget, min_ratio=5.35)
            if "OFFLINE" in o["text"]] == ["OFFLINE", "OFFLINE"], "OFFLINE got brighter than 0.50"


# --- a computed filter: brightness(n) ---------------------------------------------------

# `#probe` holds the text. Its top-left corner shows the background behind the text, and
# its `.ink` block is painted in the text's own colour, so both can be read off a real
# screenshot: (markup around the probe, the probe's own style, painted text, painted back).
_PROBE = ('<div id="probe" style="width: 120px; padding: 12px; font: 16px sans-serif; {style}">probe'
          '<div class="ink" style="width: 16px; height: 16px; background: currentColor"></div></div>')
FILTER_CASES = {
    "no-filter": ("{probe}", "background: #202020; color: #404040", 64, 32),
    "a-filter-that-leaves-a-grey-alone": ("{probe}", "filter: saturate(0.5); background: #202020; color: #404040", 64, 32),
    "on-the-element-and-its-own-background": ("{probe}", "filter: brightness(2); background: #202020; color: #404040", 128, 64),
    "a-percentage": ("{probe}", "filter: brightness(50%); background: #404040; color: #808080", 64, 32),
    "two-of-them": ("{probe}", "filter: brightness(2) brightness(1.5); background: #202020; color: #404040", 192, 96),
    "on-the-text-never-the-background-behind-it": (
        '<div style="background: #202020">{probe}</div>', "filter: brightness(2); color: #404040", 128, 32),
    "on-an-ancestor-reaches-all-it-holds": (
        '<div style="filter: brightness(2)"><div style="background: #202020">{probe}</div></div>',
        "color: #404040", 128, 64),
    "on-a-layer-between-the-two": (
        '<div style="background: #202020"><div style="filter: brightness(2); background: #202020">'
        '<div style="background: rgba(64, 64, 64, 0.5)">{probe}</div></div></div>', "color: #404040", 128, 96),
    "a-translucent-layer-over-an-unlit-ground": (
        '<div style="background: #202020">{probe}</div>',
        "filter: brightness(2); background: rgba(64, 64, 64, 0.5); color: #404040", 128, 80),
    "translucent-text": (
        '<div style="background: #202020">{probe}</div>',
        "filter: brightness(2); color: rgba(64, 64, 64, 0.5)", 80, 32),
    "clamped-at-255": ("{probe}", "filter: brightness(40); background: #1a1a1a; color: #ffffff", 255, 255),
    "clamped-at-each-step": (
        '<div style="filter: brightness(0.5)">{probe}</div>',
        "filter: brightness(40); background: #1a1a1a; color: #808080", 128, 128),
}


def _painted(page, selector, x=2, y=2):
    """What the browser really painted at a point of `selector`: a grey level."""
    box = page.locator(selector).bounding_box()
    png = page.screenshot(clip={"x": box["x"] + x, "y": box["y"] + y, "width": 1, "height": 1})
    r, g, b = Image.open(io.BytesIO(png)).convert("RGB").getpixel((0, 0))
    assert r == g == b, (r, g, b)
    return r


@pytest.mark.parametrize("markup, style, text, back", FILTER_CASES.values(), ids=FILTER_CASES.keys())
def test_a_brightness_filter_is_scored_as_the_browser_paints_it(isolated_page, markup, style, text, back):
    """RED before the guard read `filter`: every case but the first two scored its unlit
    colours. Each `fg` and `bg` is the guard's; what it is held to is the screenshot."""
    page = isolated_page
    page.set_content('<style>html, body { background: #000; margin: 0; }</style><div id="root">'
                     + markup.replace("{probe}", _PROBE.format(style=style)) + "</div>")
    assert abs(_painted(page, "#probe") - back) <= 1          # the expectation is the browser's
    assert abs(_painted(page, "#probe .ink", 8, 8) - text) <= 1
    offender = next(o for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100) if o["id"] == "probe")
    assert offender["fg"] == f"rgb({text}, {text}, {text})", offender
    assert offender["bg"] == f"rgb({back}, {back}, {back})", offender


def test_a_filter_that_washes_a_tile_out_is_an_offender_and_the_real_one_isnt(isolated_page):
    """Findings 14 and 43, on a tile as the audit panel draws it under the real
    global.css. RED before the guard read `filter`: brightness(40) paints white on white
    and scored as the unlit tile, with nothing reported.
    test_audit_panel_58_js has it on the real panel."""
    page = isolated_page
    with open(GLOBAL_CSS, encoding="utf-8") as fh:
        css = fh.read()
    page.set_content(f"""<style>{css}</style>
      <div id="root" style="background: #000; padding: 8px">
        <button type="button" class="fcc-audit-tile-box fcc-audit-tile" style="background: #1a1a1a; border: 1px solid #555">
          <span id="name" style="color: #fff">#99 Some Brand PLA (Red)</span>
          <span id="word" class="fcc-audit-tile-word">found, no label read</span>
        </button>
      </div>""")
    page.hover("button.fcc-audit-tile")
    assert page.evaluate("getComputedStyle(document.querySelector('button.fcc-audit-tile')).filter") == "brightness(1.3)"
    root = page.locator("#root")
    assert conftest.contrast_offenders(root) == []
    page.add_style_tag(content="button.fcc-audit-tile:hover { filter: brightness(40); }")
    offenders = conftest.contrast_offenders(root)
    assert sorted(o["id"] for o in offenders) == ["name", "word"], offenders
    assert all(o["bg"] == "rgb(255, 255, 255)" and o["ratio"] < 1.5 for o in offenders), offenders


# --- opacity, and every per-pixel filter function (Group 68.10) ---------------------------

# (markup around the probe, the probe's own style, painted text, painted back), as above.
OPACITY_CASES = {
    "on-the-text-element": ('<div style="background: #202020">{probe}</div>', "opacity: 0.5; color: #e0e0e0", 128, 32),
    "on-the-element-and-its-own-background": (
        '<div style="background: #202020">{probe}</div>', "opacity: 0.5; background: #606060; color: #e0e0e0", 128, 64),
    "nested-groups-multiply": (
        '<div style="background: #000"><div style="opacity: 0.5"><div style="opacity: 0.5">{probe}</div></div></div>',
        "background: #808080; color: #c8c8c8", 50, 32),
    "an-opaque-ground-inside-a-group-lets-the-page-through": (
        '<div style="background: #c8c8c8"><div style="opacity: 0.5"><div style="background: #000000">{probe}</div></div></div>',
        "color: #c8c8c8", 200, 100),
    "translucent-text-in-a-group": (
        '<div style="background: #000">{probe}</div>', "opacity: 0.5; color: rgba(200, 200, 200, 0.5)", 50, 0),
    "a-filter-before-the-opacity": (
        '<div style="background: #000">{probe}</div>',
        "filter: brightness(2); opacity: 0.5; background: #404040; color: #606060", 96, 64),
    "the-opacity-filter-function": (
        '<div style="background: #202020">{probe}</div>', "filter: opacity(0.5); background: #606060; color: #e0e0e0", 128, 64),
}


@pytest.mark.parametrize("markup, style, text, back", OPACITY_CASES.values(), ids=OPACITY_CASES.keys())
def test_opacity_is_scored_as_the_browser_paints_it(isolated_page, markup, style, text, back):
    """An element's opacity dims its whole group, its backgrounds and its text alike,
    over what lies behind it. RED before 68.10: every case scored at full strength."""
    page = isolated_page
    page.set_content('<style>html, body { background: #000; margin: 0; }</style><div id="root">'
                     + markup.replace("{probe}", _PROBE.format(style=style)) + "</div>")
    assert abs(_painted(page, "#probe") - back) <= 1          # the expectation is the browser's
    assert abs(_painted(page, "#probe .ink", 8, 8) - text) <= 1
    offender = next(o for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100) if o["id"] == "probe")
    assert offender["fg"] == f"rgb({text}, {text}, {text})", offender
    assert offender["bg"] == f"rgb({back}, {back}, {back})", offender


def _painted_rgb(page, selector, x=2, y=2):
    """What the browser really painted at a point of `selector`, in colour."""
    box = page.locator(selector).bounding_box()
    png = page.screenshot(clip={"x": box["x"] + x, "y": box["y"] + y, "width": 1, "height": 1})
    return Image.open(io.BytesIO(png)).convert("RGB").getpixel((0, 0))


# (the probe's own style, painted text, painted back), on the black page.
FUNCTION_CASES = {
    "grayscale": ("filter: grayscale(1); background: #ff0000; color: #0000ff", (18, 18, 18), (54, 54, 54)),
    "grayscale-part-way": ("filter: grayscale(0.5); background: #ff0000; color: #00ff00", (91, 219, 91), (155, 27, 27)),
    "sepia": ("filter: sepia(1); background: #404040; color: #c0c0c0", (255, 231, 180), (86, 77, 60)),
    "saturate": ("filter: saturate(2); background: #806040; color: #4080c0", (9, 137, 255), (155, 91, 27)),
    "hue-rotate": ("filter: hue-rotate(90deg); background: #ff0000; color: #0000ff", (255, 0, 37), (0, 91, 0)),
    "invert": ("filter: invert(1); background: #202020; color: #c0c0c0", (63, 63, 63), (223, 223, 223)),
    "invert-part-way": ("filter: invert(0.25); background: #202020; color: #c0c0c0", (160, 160, 160), (80, 80, 80)),
    "contrast": ("filter: contrast(1.5); background: #404040; color: #a0a0a0", (176, 176, 176), (32, 32, 32)),
    "percentages": ("filter: grayscale(100%) invert(25%); background: #202020; color: #c0c0c0", (160, 160, 160), (80, 80, 80)),
    "in-order": ("filter: invert(1) brightness(0.4); background: #404040; color: #c0c0c0", (25, 25, 25), (76, 76, 76)),
    "in-order-reversed": ("filter: brightness(0.4) invert(1); background: #404040; color: #c0c0c0", (178, 178, 178), (229, 229, 229)),
}


@pytest.mark.parametrize("style, text, back", FUNCTION_CASES.values(), ids=FUNCTION_CASES.keys())
def test_each_filter_function_is_scored_as_the_browser_paints_it(isolated_page, style, text, back):
    """Each per-pixel filter function, by the Filter Effects spec's formula in sRGB,
    clamped at each step and in the order written. RED before 68.10: only
    brightness() was read, so each scored its unfiltered colours."""
    page = isolated_page
    page.set_content('<style>html, body { background: #000; margin: 0; }</style><div id="root">'
                     + _PROBE.format(style=style) + "</div>")
    for got, want in ((_painted_rgb(page, "#probe"), back), (_painted_rgb(page, "#probe .ink", 8, 8), text)):
        assert all(abs(g - w) <= 1 for g, w in zip(got, want)), (got, want)   # the expectation is the browser's
    offender = next(o for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100) if o["id"] == "probe")
    assert offender["fg"] == "rgb({}, {}, {})".format(*text), offender
    assert offender["bg"] == "rgb({}, {}, {})".format(*back), offender
    assert offender["unmodelled"] == [], offender


def test_a_filter_the_guard_cant_model_is_named_and_left_out(isolated_page):
    """drop-shadow(), blur() and url() aren't modelled: the score leaves them out and
    the failure names them. RED before 68.10: nothing named them."""
    page = isolated_page
    page.set_content('<style>html, body { background: #000; margin: 0; }</style><div id="root">'
                     + _PROBE.format(style="filter: drop-shadow(0 0 0 transparent) brightness(2); "
                                           "background: #202020; color: #404040") + "</div>")
    offender = next(o for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100) if o["id"] == "probe")
    assert (offender["fg"], offender["bg"]) == ("rgb(128, 128, 128)", "rgb(64, 64, 64)"), offender
    assert offender["unmodelled"] == ["drop-shadow(rgba(0, 0, 0, 0) 0px 0px 0px) on div#probe"], offender
    with pytest.raises(AssertionError) as caught:
        conftest.check_contrast(page.locator("#root"), min_ratio=100)
    assert "the guard can't model drop-shadow(rgba(0, 0, 0, 0) 0px 0px 0px) on div#probe" in str(caught.value)


def test_a_dimmed_offender_says_what_dimmed_it(isolated_page):
    """The failure names each opacity that took the text's group down, so a reader
    sees why text that reads fine at full strength failed (2.59:1 as painted). RED
    before 68.10: the text scored 6.23:1 at full strength and passed."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="background: #202020; padding: 8px">
        <div class="dim-card" style="opacity: 0.5">
          <span id="probe" style="color: #a0a0a0">dimmed words</span>
        </div>
      </div>""")
    with pytest.raises(AssertionError) as caught:
        conftest.check_contrast(page.locator("#root"))
    assert "dimmed by opacity 0.5 on div.dim-card" in str(caught.value), str(caught.value)
    assert [o["id"] for o in conftest.contrast_offenders(page.locator("#root"))] == ["probe"]


def test_text_its_groups_dim_to_almost_nothing_is_skipped(isolated_page):
    """Under 5% (opacity and opacity() multiplied up the chain) the text isn't drawn
    to be read: a Bootstrap .fade without .show is opacity 0. At 6% it is scored.
    RED before 68.10: an ancestor's opacity was never read, so the faint words
    inside the 4% group were scored at full strength and reported."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="background: #202020; padding: 8px">
        <div style="opacity: 0.2"><div style="filter: opacity(0.2)">
          <span id="gone" style="color: #303030">faint words in a 4% group</span>
        </div></div>
        <div style="opacity: 0.3"><div style="filter: opacity(0.2)">
          <span id="kept" style="color: #303030">faint words in a 6% group</span>
        </div></div>
      </div>""")
    assert [o["id"] for o in conftest.contrast_offenders(page.locator("#root"))] == ["kept"]


# --- a look on its way, and a disabled control (Group 68.10) -------------------------------

def _start(page, js):
    """Changes the page once its first look is drawn, so a transition starts."""
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    page.evaluate(js)


def test_a_window_fading_in_is_scored_as_it_will_be_drawn(isolated_page):
    """A 60 s fade from 0.2 to 1, read as it starts. RED on the first group model
    (fa724c83): it scored the text at 0.2, as the container suite's windows
    caught at 0.44 were."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="background: #202020; padding: 8px">
        <div id="fade" style="opacity: 0.2; transition: opacity 60s linear">
          <span id="probe" style="color: #e0e0e0">words</span>
        </div>
      </div>""")
    _start(page, "() => { document.getElementById('fade').style.opacity = '1'; }")
    assert float(page.evaluate("getComputedStyle(document.getElementById('fade')).opacity")) < 0.5
    offender = next(o for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100) if o["id"] == "probe")
    assert (offender["fg"], offender["bg"], offender["dimmed"]) == ("rgb(224, 224, 224)", "rgb(32, 32, 32)", []), offender


def test_a_window_fading_out_is_left_out(isolated_page):
    """A fade to 0, read as it starts: it is on its way to not being drawn.
    RED on fa724c83: it scored the text at nearly full strength."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="background: #202020; padding: 8px">
        <div id="fade" style="opacity: 1; transition: opacity 60s linear">
          <span id="probe" style="color: #e0e0e0">words</span>
        </div>
      </div>""")
    _start(page, "() => { document.getElementById('fade').style.opacity = '0'; }")
    assert float(page.evaluate("getComputedStyle(document.getElementById('fade')).opacity")) > 0.5
    assert [o["id"] for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100)] == []


def test_a_pop_in_animation_is_scored_as_it_ends(isolated_page):
    """FCC's popIn shape, 0 to 1, read as it starts: scored at its end. RED on
    fa724c83: at the start its opacity is 0, so the text was skipped."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #000; margin: 0; font: 16px sans-serif; }
        @keyframes pop { 0% { opacity: 0; } 100% { opacity: 1; } }
        #pop { animation: pop 60s linear; }</style>
      <div id="root" style="background: #202020; padding: 8px">
        <div id="pop"><span id="probe" style="color: #e0e0e0">words</span></div>
      </div>""")
    assert float(page.evaluate("getComputedStyle(document.getElementById('pop')).opacity")) < 0.05
    offender = next(o for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100) if o["id"] == "probe")
    assert (offender["fg"], offender["dimmed"]) == ("rgb(224, 224, 224)", []), offender


def test_a_colour_change_on_its_way_is_scored_at_its_end(isolated_page):
    """Bootstrap's buttons change colour over 0.15 s (a focus, a hover): read in the
    middle, "No, cancel" scored 4.04:1 in the container suite. The text's own colour
    and background, and a colour a span inherits from its changing button, are read
    at their end. RED before 68.10 too."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #000; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="padding: 8px">
        <span id="probe" style="color: #404040; background: #202020;
                                transition: color 60s linear, background-color 60s linear">words</span>
        <button id="btn" style="color: #404040; background: #000; border: 0;
                                transition: color 60s linear"><span id="inherits">inner</span></button>
      </div>""")
    _start(page, """() => {
        const p = document.getElementById('probe');
        p.style.color = '#e0e0e0'; p.style.backgroundColor = '#000000';
        document.getElementById('btn').style.color = '#e0e0e0';
    }""")
    assert page.evaluate("getComputedStyle(document.getElementById('inherits')).color") != "rgb(224, 224, 224)"
    offenders = {o["id"]: o for o in conftest.contrast_offenders(page.locator("#root"), min_ratio=100)}
    assert (offenders["probe"]["fg"], offenders["probe"]["bg"]) == ("rgb(224, 224, 224)", "rgb(0, 0, 0)"), offenders["probe"]
    assert offenders["inherits"]["fg"] == "rgb(224, 224, 224)", offenders["inherits"]


def test_a_disabled_controls_own_dimming_is_left_out_but_its_colours_still_count(isolated_page):
    """WCAG exempts an inactive control, and Bootstrap draws one at 0.65: white on
    #6c757d passes (4.69:1) at full strength and fails (about 3.5:1) dimmed. The same
    button enabled is held to its dimmed look; a disabled one whose own colours fail
    is still reported. RED on fa724c83: the two disabled ones passing at full strength
    were reported."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #121212; margin: 0; font: 16px sans-serif; }
        .dim { opacity: 0.65; background: #6c757d; color: #ffffff; border: 0; padding: 6px; }</style>
      <div id="root" style="padding: 8px">
        <button id="disabled" class="dim" disabled>disabled</button>
        <div id="aria" class="dim" role="button" aria-disabled="true">aria</div>
        <button id="enabled" class="dim">enabled</button>
        <button id="faint" disabled style="opacity: 0.65; background: #555555; color: #666666; border: 0">faint</button>
      </div>""")
    offenders = {o["id"]: o for o in conftest.contrast_offenders(page.locator("#root"))}
    assert sorted(offenders) == ["enabled", "faint"], offenders
    assert offenders["enabled"]["dimmed"] == ["opacity 0.65 on button#enabled.dim"], offenders["enabled"]
    assert (offenders["faint"]["fg"], offenders["faint"]["bg"], offenders["faint"]["dimmed"]) == \
        ("rgb(102, 102, 102)", "rgb(85, 85, 85)", []), offenders["faint"]


def test_a_disabled_control_dimmed_to_almost_nothing_is_still_skipped(isolated_page):
    """The exemption leaves the control's dimming out of its score, not out of the
    5% skip: a disabled control at opacity 0.02 isn't drawn to be read."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #121212; margin: 0; font: 16px sans-serif; }</style>
      <div id="root" style="padding: 8px">
        <button id="gone" disabled style="opacity: 0.02; background: #555555; color: #666666; border: 0">gone</button>
      </div>""")
    assert conftest.contrast_offenders(page.locator("#root")) == []


def test_scoring_a_root_with_nothing_drawn_yet_fails_saying_so(isolated_page):
    """A root whose text is all dimmed to under 5% (a window not shown yet) would
    pass with nothing scored: check_contrast says so instead. A root with some of
    its text drawn, and one with no text at all, pass as before. RED on fa724c83:
    the first passed."""
    page = isolated_page
    page.set_content("""<style>html, body { background: #121212; margin: 0; font: 16px sans-serif; }</style>
      <div id="hidden"><div style="opacity: 0"><span style="color: #e0e0e0">later</span></div></div>
      <div id="mixed"><div style="opacity: 0"><span style="color: #e0e0e0">later</span></div>
                      <span style="color: #e0e0e0">now</span></div>
      <div id="empty"><div style="width: 10px; height: 10px; background: #333333"></div></div>""")
    with pytest.raises(AssertionError, match=r"is drawn to be read yet: its 1 piece\(s\) of text"):
        conftest.check_contrast(page.locator("#hidden"))
    conftest.check_contrast(page.locator("#mixed"))
    conftest.check_contrast(page.locator("#empty"))
