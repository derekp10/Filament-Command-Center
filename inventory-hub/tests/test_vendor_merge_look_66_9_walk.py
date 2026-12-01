"""Group 66.9's picture walk (Derek, 2026-11-30): how the merge window and its question read.

The window's pairs read as one run-on line: "I had to sit and process it for a few seconds to
figure out what was going on. I think the keep and merge sections should more clearly display
the data so that it doesn't feel like one runon string in there." And the question named its
filaments in a line ("#160 PETG Orange, #161 PETG Pink, #162 PETG Green and 1 more"): "listing
the actual filaments like we've done for other things would be a good idea too", the Low stock
window's rows (his pick of the two looks shown, over the audit's colour tiles).

Now each manufacturer is a line of cells, its filament count and its empty spool weight in
columns that line up under one header (a phone stacks them in words under the name), each pair
row says it all in words to a screen reader, and the question shows the pair the same way, then
every filament that moves as a Low stock row: its colour, its words and tags, its number, in
that list's order, never "and N more". A long list scrolls in its frame and is then a Tab stop.

Hermetic: the shared Edit Filament page (tests/edit_filament_harness.py) with the dashboard's
global.css added, so the named text sizes are the page's own. RED on b127a3ea: no header, no
cells, no list (the dry run's rows are routes_locations._plan_filament, pinned in
test_vendor_merge_66_9.py's TestDryRun).
"""
from __future__ import annotations

from pathlib import Path

from edit_filament_harness import errors
from test_vendor_merge_page_66_9 import (  # noqa: F401 (vm: the page fixture)
    PLAN, _answer_merge, _open_window, _plan_painted, _q, fil, vm)

GLOBAL_CSS = Path(__file__).resolve().parents[1] / "static" / "css" / "global.css"
Q = "#fcc-vendor-merge-confirm"


def _styled(page):
    page.add_style_tag(path=str(GLOBAL_CSS))
    return page


def _ask(page, plan=PLAN):
    _answer_merge(page, plan=plan)
    _open_window(page, 35)
    page.locator("#fcc-vendor-merge button.fcc-vm-row").first.click()
    _plan_painted(page)


# --- the window ------------------------------------------------------------------------

def test_the_numbers_line_up_in_columns_under_the_header(vm):
    _open_window(_styled(vm), 35)
    geo = vm.evaluate("""() => {
        const win = document.querySelector('#fcc-vendor-merge');
        const r = (el) => el.getBoundingClientRect();
        const head = win.querySelector('.fcc-vm-colhead');
        const rows = Array.from(win.querySelectorAll('.fcc-vm-row'));
        const rights = (cls) => rows.flatMap((row) => Array.from(row.querySelectorAll(cls)).map((c) => r(c).right));
        return { head: head ? head.innerText.replace(/\\s+/g, ' ').trim() : null,
                 headN: r(head.querySelector('.fcc-vm-c3')).right, headW: r(head.querySelector('.fcc-vm-c4')).right,
                 cellsN: rights('.fcc-vm-c3'), cellsW: rights('.fcc-vm-c4'),
                 keepTop: r(rows[0].querySelector('.fcc-vm-l1 .fcc-vm-name')).top,
                 mergeTop: r(rows[0].querySelector('.fcc-vm-l2 .fcc-vm-name')).top,
                 overflow: rows.filter((row) => row.scrollWidth > row.clientWidth + 1).length };
    }""")
    assert geo["head"] == "Manufacturer Filaments Empty spool"
    # The pair's two lines, then Acme, Overture, Sunlu #4 and the open one's own row.
    assert len(geo["cellsN"]) == 6 and len(geo["cellsW"]) == 6
    assert all(abs(x - geo["headN"]) <= 1 for x in geo["cellsN"]), geo
    assert all(abs(x - geo["headW"]) <= 1 for x in geo["cellsW"]), geo
    assert geo["mergeTop"] > geo["keepTop"] + 5          # each manufacturer on a line of its own
    assert geo["overflow"] == 0
    assert errors(vm) == []


def test_a_manufacturer_row_says_its_facts_in_words_to_a_screen_reader(vm):
    _open_window(_styled(vm), 35)
    said = vm.evaluate("""() => Array.from(document.querySelectorAll('#fcc-vendor-merge button.fcc-vm-solo'))
        .map((b) => b.getAttribute('aria-label'))""")
    assert said[0] == ("Merge <b>Acme & Co</b> #50 (0 filaments, no empty spool weight) and Sunlu #35: "
                       "the question says which is kept.")
    assert "Merge Sunlu #4 (42 filaments, empty spool 167 g) and Sunlu #35" in said[2]
    # The open one's row is no button, and says it is the one being edited.
    own = vm.locator("#fcc-vendor-merge .fcc-vm-row-open").inner_text().replace("\n", " ")
    assert own.split() == ["Sunlu", "#35", "editing", "4", "none"]


def test_a_phone_stacks_each_manufacturer_with_its_facts_in_words(vm):
    vm.set_viewport_size({"width": 390, "height": 844})
    _open_window(_styled(vm), 35)
    got = vm.evaluate("""() => {
        const win = document.querySelector('#fcc-vendor-merge');
        const pair = win.querySelector('button.fcc-vm-pair');
        const f = (line) => pair.querySelector(line + ' .fcc-vm-f').innerText.replace(/\\s+/g, ' ').trim();
        const rows = Array.from(win.querySelectorAll('.fcc-vm-row'));
        const r = (el) => el.getBoundingClientRect();
        return { head: getComputedStyle(win.querySelector('.fcc-vm-colhead')).display,
                 keep: f('.fcc-vm-l1'), merge: f('.fcc-vm-l2'),
                 solo: win.querySelector('button.fcc-vm-solo .fcc-vm-f').innerText.replace(/\\s+/g, ' ').trim(),
                 factsUnderName: r(pair.querySelector('.fcc-vm-l1 .fcc-vm-f')).top >= r(pair.querySelector('.fcc-vm-l1 .fcc-vm-name')).bottom - 1,
                 goBelow: r(pair.querySelector('.fcc-vm-go')).top >= r(pair.querySelector('.fcc-vm-l2 .fcc-vm-f')).bottom - 1,
                 overflow: rows.filter((row) => row.scrollWidth > row.clientWidth + 1).length,
                 wide: win.querySelector('.fcc-vm-panel').scrollWidth <= win.querySelector('.fcc-vm-panel').clientWidth + 1 };
    }""")
    assert got["head"] == "none"
    assert got["keep"] == "42 filaments · 167 g empty spool"
    assert got["merge"] == "4 filaments · no empty spool weight"
    assert got["solo"] == "0 filaments · no empty spool weight"
    assert got["factsUnderName"] and got["goBelow"]
    assert got["overflow"] == 0 and got["wide"]


# --- the question ----------------------------------------------------------------------

def test_the_question_lists_every_filament_as_a_low_stock_row(vm):
    _ask(_styled(vm))
    rows = vm.evaluate("""() => Array.from(document.querySelectorAll('#fcc-vendor-merge-confirm [data-vmq-fils] .fcc-vmq-fil'))
        .map((li) => { const sw = li.firstElementChild;
            return { title: li.title, tags: Array.from(li.querySelectorAll('.fcc-vm-tag')).map((t) => t.textContent),
                     paint: getComputedStyle(sw).backgroundImage + ' ' + getComputedStyle(sw).backgroundColor,
                     round: getComputedStyle(sw).borderRadius, w: sw.getBoundingClientRect().width }; })""")
    assert [r["title"] for r in rows] == ["#162 PETG - Green", "#160 PETG - Orange", "#161 PETG - Pink", "#163 PETG - Yellow"]
    assert rows[0]["tags"] == ["Matte"] and all(r["tags"] == [] for r in rows[1:])
    # Each row wears its own colour: a two-colour filament both, a plain one its one.
    assert "0, 166, 80" in rows[0]["paint"] and "30, 144, 255" in rows[0]["paint"], rows[0]
    assert "255, 128, 0" in rows[1]["paint"] and "255, 105, 180" in rows[2]["paint"] and "255, 215, 0" in rows[3]["paint"]
    assert all(r["round"] == "50%" and 17 <= r["w"] <= 20 for r in rows)
    # The pair, in the window's columns: the kept one first.
    q = _q(vm)
    assert q["pair"]["keep"] == ["keep", "Sunlu #4", "42", "167 g"]
    assert q["pair"]["merge"] == ["merge", "Sunlu #35", "4", "none"]
    assert q["moves"].startswith("🗑️ Delete Sunlu #35: its 4 filaments move to Sunlu #4")
    assert "more" not in " ".join(q["fils"])
    assert errors(vm) == []


def test_a_filaments_words_and_tags_are_text_never_markup(vm):
    plan = dict(PLAN, plan=dict(PLAN["plan"], filaments=[
        dict(fil(170, "Red", "ff0000", ("<i>Silk</i>",)), display="PETG - <b>Red</b> & Co")]))
    _ask(_styled(vm), plan)
    html = vm.evaluate("() => document.querySelector('#fcc-vendor-merge-confirm [data-vmq-fils]').innerHTML")
    assert "&lt;b&gt;Red&lt;/b&gt; &amp; Co" in html and "&lt;i&gt;Silk&lt;/i&gt;" in html
    assert "<b>" not in html and "<i>" not in html
    assert _q(vm)["fils"] == ["PETG - <b>Red</b> & Co <i>Silk</i> #170"]


def test_a_plan_from_an_older_fcc_still_lists_its_filaments(vm):
    """A plan with only the record's name and material (an FCC from before the walk)."""
    plan = dict(PLAN, plan=dict(PLAN["plan"], filaments=[{"id": 160, "name": "Orange", "material": "PETG"}]))
    _ask(_styled(vm), plan)
    assert _q(vm)["fils"] == ["PETG Orange #160"]
    assert errors(vm) == []


def test_a_long_list_scrolls_in_its_frame_and_only_then_is_a_tab_stop(vm):
    _ask(_styled(vm))
    short = vm.evaluate(f"""() => {{ const s = document.querySelector('{Q} [data-vmq-fils-scroll]');
        return {{ tab: s.getAttribute('tabindex'), role: s.getAttribute('role') }}; }}""")
    assert short == {"tab": None, "role": None}
    vm.keyboard.press("Escape")
    vm.wait_for_timeout(60)
    many = dict(PLAN, plan=dict(PLAN["plan"], filaments=[fil(200 + i, f"Colour {i:02d}", "336699") for i in range(42)]))
    _answer_merge(vm, plan=many)
    vm.wait_for_timeout(750)            # past the double-click shield the Escape's close armed
    vm.locator("#fcc-vendor-merge button.fcc-vm-row").first.click()
    _plan_painted(vm)
    got = vm.evaluate(f"""() => {{ const s = document.querySelector('{Q} [data-vmq-fils-scroll]');
        const yes = document.querySelector('{Q} [data-vmq="yes"]').getBoundingClientRect();
        return {{ tab: s.tabIndex, role: s.getAttribute('role'), scrolls: s.scrollHeight > s.clientHeight,
                  rows: s.querySelectorAll('.fcc-vmq-fil').length,
                  yesInView: yes.bottom <= window.innerHeight && yes.top >= 0 }}; }}""")
    assert got == {"tab": 0, "role": "region", "scrolls": True, "rows": 42, "yesInView": True}


def test_a_manufacturers_number_stays_with_its_name_on_a_phone(vm):
    """The walk's phone picture read "Merge Sunlu #35 into Sunlu / #4?": the number keeps to
    the word before it (global.css's .fcc-keep-whole), in the title, the line over the
    filaments and the window's names, with the text unchanged."""
    vm.set_viewport_size({"width": 412, "height": 915})
    _ask(_styled(vm))
    got = vm.evaluate(f"""() => {{
        const whole = (el) => Array.from(el.querySelectorAll('.fcc-keep-whole'));
        const t = document.querySelector('{Q} [data-vmq-title]');
        const cap = document.querySelector('{Q} .fcc-vmq-move-cap');
        return {{ title: t.textContent, kept: whole(t).map((s) => s.textContent),
                  cap: whole(cap).map((s) => s.textContent),
                  oneLine: whole(t).concat(whole(cap)).every((s) => s.getClientRects().length === 1),
                  names: whole(document.querySelector('#fcc-vendor-merge [data-vm-body]')).length }};
    }}""")
    assert got["title"] == "🔗 Merge Sunlu #35 into Sunlu #4?"
    assert got["kept"] == ["Sunlu #35", "Sunlu #4"] and got["cap"] == ["Sunlu #35", "Sunlu #4"]
    assert got["oneLine"] and got["names"] >= 6


def test_an_old_plan_never_stays_on_the_question(vm):
    """⇄ asks the other way round: while it is asked, and when it fails, nothing of the
    plan drawn before it is left (its pair or its filaments)."""
    _ask(_styled(vm))
    vm.evaluate("() => { window.__answers['POST /api/vendors/4/merge_into/35'] = '__hold__'; }")
    vm.locator(f'{Q} [data-vmq="swap"]').click()
    vm.wait_for_timeout(40)
    q = _q(vm)
    assert q["lines"] == ["Checking what moves…"] and q["pair"]["keep"] == [] and q["moves"] is None and q["fils"] == []
    vm.evaluate("() => window.__held['/api/vendors/4/merge_into/35']("
                "{ success: false, msg: \"Couldn't read manufacturer #4 from Spoolman.\" }, 502)")
    vm.wait_for_timeout(60)
    q = _q(vm)
    assert q["lines"][0].startswith("⚠️ Couldn't check the merge")
    assert q["pair"]["keep"] == [] and q["moves"] is None and q["fils"] == []
