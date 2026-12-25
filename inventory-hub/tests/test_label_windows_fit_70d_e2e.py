"""Group 70d: 🛒 Queue's window and a place's label window on every screen (dev's real page).

Laid out on 2026-12-23 at nine window sizes and three Text sizes, both windows broke where
nobody had looked yet:

  - on a phone, a job FCC is unsure of drew its third answer, "It didn't print", past the
    window's right edge (at Standard on a 360 px phone, from Large on a 390 px one);
  - at Extra Large on a phone the card 🖨️ setting's dropdown was cut at the same edge;
  - on a phone held sideways the print queue's list had no room at all and the window didn't
    scroll, and on a short laptop at Extra Large three print jobs left 33 px of it;
  - a place's foot kept its total beside its three buttons whatever room that left: a column
    of single words over most of a sideways phone;
  - a place's long name was cut in its line on a phone at Extra Large;
  - a place's − and + were 27 px wide under a finger (the print queue's are 44 px there).

READ-ONLY: the places, the queue, the print jobs, the pictures and every write are answered in
the browser (print_queue_page_harness.real_queue_page / real_place_page).
"""
from __future__ import annotations

import pytest

import conftest
from print_queue_page_harness import (JOBS, LIST, PLACE_WINDOW, WINDOW, _job, big_room, real_place_page,
                                      real_queue_page, tick)

pytestmark = pytest.mark.usefixtures("require_server")

WINDOWS = ((1600, 1300), (1366, 657), (1280, 689), (820, 1180), (600, 960), (412, 915), (390, 844), (360, 640),
           (844, 390))
SIZES = ("standard", "large", "xlarge")

# Three print jobs at once: one that asks (three answers), one printing, one waiting.
THREE_JOBS = (
    _job("j1", "unsure", labels=[{"id": 58, "type": "spool", "display": "#58"}]),
    _job("j2", "taken", labels=[{"id": 57, "type": "spool", "display": "#57", "copies": 3}]),
    _job("j3", "waiting", labels=[{"id": 12, "type": "filament", "display": "#12"}]),
)

SPOOLS = {"ROOM-1-DRYBOX-1": [
    {"id": n, "display": f"#{n} Example PLA (Blue)", "is_ghost": False, "archived": False,
     "details": {"needs_label_print": n == 57}} for n in (57, 58, 59)]}

# What of the window `root` a person can't see or reach. The floating pills are hidden first:
# they move (Derek, 2026-12-23).
OUT_JS = r"""([root, scroller]) => {
    const w = document.querySelector(root), b = w.getBoundingClientRect(), out = [];
    const shown = (e) => { const r = e.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
    const name = (e) => `${e.tagName.toLowerCase()} "${(e.innerText || e.getAttribute('aria-label') || e.className || '')
        .trim().replace(/\s+/g, ' ').slice(0, 40)}"`;
    if (document.documentElement.scrollWidth > document.documentElement.clientWidth + 1) out.push('the page scrolls sideways');
    if (b.left < -0.5 || b.right > innerWidth + 0.5 || b.top < -0.5 || b.bottom > innerHeight + 0.5) out.push('the window leaves the screen');
    const all = Array.from(w.querySelectorAll('*')).filter(shown);
    all.filter((e) => { const r = e.getBoundingClientRect(); return r.right > b.right + 0.5 || r.left < b.left - 0.5; })
        .slice(0, 3).forEach((e) => out.push(`${name(e)} sticks out`));
    all.forEach((e) => { const c = getComputedStyle(e), clips = (v) => v === 'hidden' || v === 'clip';
        if (clips(c.overflowX) && e.scrollWidth > e.clientWidth + 1 && (e.innerText || '').trim() && !e.closest('[title]')) out.push(`${name(e)} cuts its words`);
        // A closed dropdown cuts its words without a word: "Add the label to this" (Derek saw it).
        if (e.tagName === 'SELECT' && e.selectedOptions.length) {
            const x = document.createElement('canvas').getContext('2d'); x.font = c.font;
            const room = e.clientWidth - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight);
            if (x.measureText(e.selectedOptions[0].text).width > room + 0.5) out.push(`the dropdown cuts "${e.selectedOptions[0].text}"`);
        }
        if (clips(c.overflowY) && e.scrollHeight > e.clientHeight + 2 && e.querySelector('button')) out.push(`${name(e)} hides what is below, and doesn't scroll`); });
    // The part that scrolls, brought to its end: how much of it, and of the list in it, is seen.
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const s = document.querySelector(scroller), box = w.querySelector('.modal-body, .fcc-pl-body');
    box.scrollTop = box.scrollHeight;
    const r = s.getBoundingClientRect(), v = box.getBoundingClientRect();
    const seen = (Math.min(r.bottom, v.bottom) - Math.max(r.top, v.top)) / rem;
    box.scrollTop = 0;
    if (seen < Math.min(6, r.height / rem - 0.1)) out.push(`only ${seen.toFixed(1)}rem of the list can be seen`);
    return out;
}"""


def _every_screen(page, root, scroller):
    """{"390x844 xlarge": [what is wrong], …} for each window size and Text size."""
    page.add_style_tag(content='[id*="fab"], .fcc-fab, #fcc-log-pill { display:none !important; }')
    wrong = {}
    for w, h in WINDOWS:
        page.set_viewport_size({"width": w, "height": h})
        for size in SIZES:
            page.evaluate("""(s) => { document.documentElement.setAttribute('data-fcc-text-size', s);
                document.dispatchEvent(new CustomEvent('fcc:text-size')); }""", size)
            page.wait_for_timeout(120)
            got = page.evaluate(OUT_JS, [root, scroller])
            if got:
                wrong[f"{w}x{h} {size}"] = got
    return wrong


def _said(wrong):
    return "\n".join(f"{at}: " + "; ".join(what) for at, what in wrong.items())


@pytest.mark.parametrize("jobs", [(), THREE_JOBS], ids=["no print jobs", "three print jobs"])
def test_the_print_queue_window_fits_every_screen(page, base_url, jobs):
    real_queue_page(page, base_url, size=(1600, 1300), jobs=jobs)
    if jobs:
        page.wait_for_function("(s) => document.querySelectorAll(s).length === 3", arg=JOBS + " .fcc-lj-row")
    wrong = _every_screen(page, WINDOW + " .modal-content", LIST)
    assert not wrong, _said(wrong)


# What FCC says of two of its labels, and #57's label in the print queue three times already.
NOTES = {"location:ROOM-1-CART-1": {"missing": ["✨", "星"]},
         "slot:ROOM-1-DRYBOX-1:1": {"cramped": "its words don't fit their space on this label, even at the smallest size"}}
QUEUED = [{"id": 57, "type": "spool", "display": "#57 Example PLA (Blue)", "copies": 3}]


@pytest.mark.parametrize("live", [False, True], ids=["a plan", "a queued place"])
def test_a_places_window_fits_every_screen(page, base_url, live):
    real_place_page(page, base_url, big_room(), contents=SPOOLS, size=(1600, 1300), queued=QUEUED, notes=NOTES, live=live)
    page.click(PLACE_WINDOW + " [data-pl-spools]")
    if live:
        page.wait_for_selector(PLACE_WINDOW + " [data-pl-live]")
    else:
        page.click(PLACE_WINDOW + ' [data-pl-spadd="ROOM-1-DRYBOX-1"]')
        page.wait_for_selector(PLACE_WINDOW + " [data-pl-in]")
    page.wait_for_function("(s) => document.querySelectorAll(s).length === 2",
                           arg=PLACE_WINDOW + " [data-pl-note]:not([hidden])")
    wrong = _every_screen(page, PLACE_WINDOW + " .fcc-pl-panel", PLACE_WINDOW + " .fcc-pl-body")
    assert not wrong, _said(wrong)
    assert conftest.contrast_offenders(page.locator(PLACE_WINDOW)) == []


FOOT_JS = """() => { const t = document.querySelector('.fcc-pl-foot .fcc-pl-total'), p = t.closest('.fcc-pl-panel');
    const line = parseFloat(getComputedStyle(t).lineHeight);
    const rects = Array.from(t.parentNode.querySelectorAll('button')).map((b) => b.getBoundingClientRect());
    return { lines: Math.round(t.getBoundingClientRect().height / line),
             rows: new Set(rects.map((r) => Math.round((r.top + r.bottom) / 2))).size,
             under: rects.every((r) => r.top >= t.getBoundingClientRect().bottom),
             share: t.closest('.fcc-pl-foot').getBoundingClientRect().height / p.getBoundingClientRect().height }; }"""


@pytest.mark.parametrize("window, size", [((820, 1180), "xlarge"), ((844, 390), "standard"), ((844, 390), "xlarge")])
def test_a_places_total_takes_a_line_of_its_own_when_its_buttons_leave_no_room(page, base_url, window, size):
    """Beside its three buttons it was squeezed into a column of single words: 60 to 83% of a
    phone held sideways, 22 to 38% of a tablet at Extra Large."""
    real_place_page(page, base_url, big_room(), size=window)
    page.evaluate("(s) => document.documentElement.setAttribute('data-fcc-text-size', s)", size)
    page.wait_for_timeout(200)
    foot = page.evaluate(FOOT_JS)
    assert foot["lines"] <= 2, foot
    assert foot["share"] < 0.45, foot
    assert foot["rows"] == 1 and foot["under"], "its buttons go under it together"
    # On a desktop the total and its buttons share the line, as in the approved picture.
    page.set_viewport_size({"width": 1600, "height": 1300})
    page.evaluate("() => document.documentElement.setAttribute('data-fcc-text-size', 'standard')")
    page.wait_for_timeout(200)
    same = page.evaluate("""() => { const mid = (s) => { const r = document.querySelector('.fcc-pl-foot ' + s).getBoundingClientRect();
        return (r.top + r.bottom) / 2; }; return Math.abs(mid('.fcc-pl-total') - mid('[data-pl-main]')) < 3; }""")
    assert same, "on a desktop the total sits beside its buttons"


def test_a_places_buttons_are_big_enough_for_a_finger(browser, base_url):
    """WCAG's 44 px where the pointer is a finger, as on the print queue's − and + (70b.6)."""
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    conftest.own_the_buffer(ctx, [])
    page = ctx.new_page()
    try:
        real_place_page(page, base_url, big_room())
        assert page.evaluate("matchMedia('(pointer: coarse)').matches")
        for width, size in ((390, "standard"), (390, "xlarge"), (360, "standard"), (360, "xlarge")):
            page.set_viewport_size({"width": width, "height": 844})
            page.evaluate("(s) => document.documentElement.setAttribute('data-fcc-text-size', s)", size)
            page.wait_for_timeout(150)
            got = page.evaluate("""([steps, tiles]) => {
                const box = (e) => e.getBoundingClientRect(), all = (s) => Array.from(document.querySelectorAll(s));
                return { small: all(steps).filter((b) => box(b).width < 43.5 || box(b).height < 43.5).length,
                         out: all(tiles).filter((t) => Array.from(t.querySelectorAll('button'))
                             .some((b) => box(b).right > box(t).right + 0.5 || box(b).left < box(t).left - 0.5)).length }; }""",
                                [PLACE_WINDOW + " [data-pl-step]", PLACE_WINDOW + " .fcc-pl-tile"])
            assert got == {"small": 0, "out": 0}, f"{width} px, {size}"
            wrong = page.evaluate(OUT_JS, [PLACE_WINDOW + " .fcc-pl-panel", PLACE_WINDOW + " .fcc-pl-body"])
            assert not wrong, f"{width} px, {size}: " + "; ".join(wrong)
    finally:
        ctx.close()


def test_a_place_id_longer_than_its_line_wraps_in_it_and_any_other_stays_whole(page, base_url):
    """A place id is kept whole; one longer than its line breaks there instead of being cut."""
    long_id = "ROOM-1-" + "-".join(["VERYLONGPLACE"] * 4)
    members = [dict(m) for m in big_room()[:6]]
    members[1].update(id=long_id, key="location:" + long_id)
    real_place_page(page, base_url, members, size=(390, 844))
    lines = page.evaluate("""() => Object.fromEntries(Array.from(document.querySelectorAll('.fcc-pl-gid')).map((e) => {
        const r = document.createRange(); r.selectNodeContents(e);
        return [e.textContent, new Set(Array.from(r.getClientRects()).map((x) => Math.round(x.top))).size]; }))""")
    assert lines.pop(long_id) > 1
    assert set(lines.values()) == {1}, lines
    wrong = page.evaluate(OUT_JS, [PLACE_WINDOW + " .fcc-pl-panel", PLACE_WINDOW + " .fcc-pl-body"])
    assert not wrong, "; ".join(wrong)


def test_the_printers_line_sits_beside_the_card_setting_where_there_is_room(page, base_url):
    """The line that says whether the printer's helper is there is always shown (Derek,
    2026-12-23), so on a desktop it takes no line of its own, its warning included. And a tick
    moves none of it, nor the list: with a short tape line the setting went up beside Look, and
    down again at the first label unticked."""
    real_queue_page(page, base_url, size=(1300, 900))
    where = """() => { const box = (s) => document.querySelector(s).getBoundingClientRect();
        const a = box('#queue-print-pref'), b = box('#queueModal [data-pq-state]'), mid = (b.top + b.bottom) / 2;
        return { beside: b.left > a.right && a.top < mid && mid < a.bottom, under: b.top >= a.bottom }; }"""
    for width in (1300, 1366, 1600):
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_timeout(200)
        assert page.evaluate(where) == {"beside": True, "under": False}, width
        tops = "() => ['#queue-print-pref', '#queue-look', '#queue-list-items'].map((s) => document.querySelector(s).getBoundingClientRect().top)"
        before, said = page.evaluate(tops), page.locator(WINDOW + " [data-pq-sub]").inner_text()
        page.locator(tick("spool:58")).click()
        assert page.locator(WINDOW + " [data-pq-sub]").inner_text() != said
        assert page.evaluate(tops) == before, width
        page.locator(tick("spool:58")).click()
    page.evaluate("""() => { const s = document.querySelector('#queueModal [data-pq-state]');
        s.textContent = 'Its helper last asked FCC for work 12 min ago, so it may not be running. The labels wait for it.'; }""")
    assert page.evaluate(where)["beside"], "its warning too"
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(250)
    assert page.evaluate(where) == {"beside": False, "under": True}


def test_the_card_setting_and_a_jobs_answers_stay_inside_a_small_phone(page, base_url):
    """The two that were cut at the right edge, named: a person must be able to press each."""
    real_queue_page(page, base_url, size=(360, 640), jobs=THREE_JOBS)
    page.wait_for_selector(JOBS + ' [data-lj-act="cancel"]')
    page.evaluate("() => document.documentElement.setAttribute('data-fcc-text-size', 'xlarge')")
    page.wait_for_timeout(200)
    inside = page.evaluate("""([root, sels]) => { const b = document.querySelector(root + ' .modal-body').getBoundingClientRect();
        return Object.fromEntries(sels.map((s) => { const r = document.querySelector(root + ' ' + s).getBoundingClientRect();
            return [s, r.width > 40 && r.left >= b.left && r.right <= b.right + 0.5]; })); }""",
                           [WINDOW, ['[data-lj-act="printed"]', '[data-lj-act="again"]', '[data-lj-act="cancel"]',
                                     "#queue-print-pref", "#queue-printer", "#queue-look"]])
    assert all(inside.values()), inside
    assert conftest.contrast_offenders(page.locator(JOBS)) == []
