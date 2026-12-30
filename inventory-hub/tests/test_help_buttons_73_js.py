"""Help for every window (Group 73), offline: the real scripts in a page with no network.

Part A, the registry (shortcuts_registry.js): the ? key's help is that of the window on top,
the global search (a Bootstrap offcanvas) and a SweetAlert2 popup with a class of its own
among them. The help closes with its window, and when another one opens over it.

The browser half on dev: test_in_app_help_73_e2e.py. The words: test_help_texts_55.py.
"""
from __future__ import annotations

import pytest

from test_audit_no_label_58_js import real_shortcut_list
from test_slow_scan_confirms_js import MODULES

LIST = "#fcc-shortcuts-overlay"

# Windows as Bootstrap and SweetAlert2 leave them in the page: an id, their class while they
# show, the z-index FCC gives them. `__say` is the event Bootstrap sends.
WINDOWS = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<div class="modal" id="wizardModal" style="z-index:1055"><div class="modal-content"><button data-fcc-help="wizard">?</button></div></div>
<div class="modal" id="spoolModal" style="z-index:1065"></div>
<div class="modal" id="plainModal" style="z-index:1055"></div>
<div class="offcanvas" id="offcanvasSearch" style="z-index:1090"><div class="offcanvas-header"><button data-fcc-help="search">?</button></div></div>
<div class="swal2-container" style="display:none"><div class="swal2-popup" id="popup"><button data-fcc-help="t-popup">?</button></div></div>
</body></html>"""

STAND_INS = r"""
window.showToast = function () {};
window.Swal = { up: false, isVisible() { return this.up; }, getPopup() { return document.getElementById('popup'); } };
window.__say = (id, what, kind) => document.getElementById(id)
    .dispatchEvent(new Event(what + '.bs.' + kind, { bubbles: true }));
window.__show = (id, kind) => { window.__say(id, 'show', kind); document.getElementById(id).classList.add('show'); };
window.__hide = (id, kind) => { document.getElementById(id).classList.remove('show'); window.__say(id, 'hidden', kind); };
window.__popup = (cls) => { const p = document.getElementById('popup'); p.className = 'swal2-popup ' + (cls || '');
    p.parentNode.style.display = cls === null ? 'none' : ''; window.Swal.up = cls !== null; };
"""

ENTRIES = r"""
window.registerHelp({ key: 't-window', title: 'The window', match: { overlay: ['fcc-t-window', 'fcc-t-question'] },
    lines: ['The window, one.', 'The window, two.'],
    sections: [{ title: 'Its part', when: '[data-t-part]', lines: ['The part, one.', 'The part, two.'] },
               { title: 'Its question', when: '#fcc-t-question', lines: ['The question, one.', 'The question, two.'] }] });
window.registerHelp({ key: 't-popup', title: 'The popup', match: { swal: 'fcc-t-popup' }, lines: ['One.', 'Two.'] });
window.registerHelp({ key: 't-panel', title: 'The panel', match: { overlay: 'fcc-t-panel' }, lines: ['One.', 'Two.'] });
"""


@pytest.fixture
def pg(isolated_page):
    p = isolated_page
    p.set_content(WINDOWS)
    p.add_script_tag(content=STAND_INS)
    for name in ("overlay_mount.js", "inv_core.js"):
        p.add_script_tag(content=(MODULES / name).read_text(encoding="utf-8"))
    real_shortcut_list(p)
    p.add_script_tag(content=(MODULES / "help_texts.js").read_text(encoding="utf-8"))
    p.add_script_tag(content=ENTRIES)
    return p


def _key(page):
    return page.evaluate("() => window.fccHelpContextKey()")


def _up(page):
    return page.evaluate("(s) => document.querySelector(s).style.display === 'block'", LIST)


def _title(page):
    return page.locator("#fcc-shortcuts-title").inner_text()


def test_the_search_panel_has_its_help_over_the_window_under_it(pg):
    """The wizard's 🔍 Advanced Search opens the panel over the wizard."""
    assert _key(pg) is None
    pg.evaluate("() => window.__show('wizardModal', 'modal')")
    assert _key(pg) == "wizard"
    pg.evaluate("() => window.__show('offcanvasSearch', 'offcanvas')")
    assert _key(pg) == "search"
    pg.evaluate("() => window.__hide('offcanvasSearch', 'offcanvas')")
    assert _key(pg) == "wizard"


@pytest.mark.parametrize("cls, key", [("offcanvas showing", "search"), ("offcanvas show", "search"),
                                      ("offcanvas show hiding", "wizard"), ("offcanvas", "wizard")])
def test_a_panel_counts_from_its_slide_in_to_its_slide_out(pg, cls, key):
    pg.evaluate("() => window.__show('wizardModal', 'modal')")
    pg.evaluate("(c) => { document.getElementById('offcanvasSearch').className = c; }", cls)
    assert _key(pg) == key


def test_of_two_windows_the_one_on_top_has_its_help(pg):
    pg.evaluate("() => { window.__show('spoolModal', 'modal'); window.__show('wizardModal', 'modal'); }")
    assert _key(pg) == "spool-window"          # 1065 over 1055, whichever came last
    pg.evaluate("() => { document.getElementById('spoolModal').style.zIndex = 1055; }")
    assert _key(pg) == "wizard"                # as high: the later one
    pg.evaluate("() => window.__show('plainModal', 'modal')")
    assert _key(pg) is None                    # one with no help: the full list


def test_an_overlay_goes_before_both(pg):
    """The Low stock list, opened from the search panel."""
    pg.evaluate("() => { window.__show('offcanvasSearch', 'offcanvas'); window.__popup('fcc-t-popup'); }")
    pg.evaluate("() => { window.__o = window.mountOverlay({ id: 'fcc-t-panel', content: '<button>x</button>' }); }")
    assert _key(pg) == "t-panel"
    pg.evaluate("() => window.__o.cleanup()")
    assert _key(pg) == "t-popup"
    pg.evaluate("() => { window.__o = window.mountOverlay({ id: 'fcc-t-plain', content: '<button>x</button>' }); }")
    assert _key(pg) is None


def test_only_a_popup_with_a_class_of_its_own_has_help(pg):
    pg.evaluate("() => { window.__show('spoolModal', 'modal'); window.__popup('fcc-t-popup'); }")
    assert _key(pg) == "t-popup"
    pg.evaluate("() => window.__popup('')")
    assert _key(pg) is None                    # another popup: the full list, as before
    pg.evaluate("() => window.__popup(null)")
    assert _key(pg) == "spool-window"


@pytest.mark.parametrize("end", ["closes", "a window opens over it"])
def test_the_panels_help_goes_with_it(pg, end):
    pg.evaluate("() => window.__show('offcanvasSearch', 'offcanvas')")
    pg.evaluate("() => document.querySelector('[data-fcc-help=\"search\"]').click()")
    assert _up(pg) and _title(pg) == "❓ Search"
    pg.evaluate("() => window.__hide('offcanvasSearch', 'offcanvas')" if end == "closes"
                else "() => window.__show('spoolModal', 'modal')")
    assert not _up(pg)


def test_a_panel_that_opens_over_a_window_closes_its_help(pg):
    pg.evaluate("() => window.__show('wizardModal', 'modal')")
    pg.evaluate("() => document.querySelector('[data-fcc-help=\"wizard\"]').click()")
    assert _up(pg)
    pg.evaluate("() => window.__show('offcanvasSearch', 'offcanvas')")
    assert not _up(pg)


def test_a_popups_help_goes_when_its_caller_says_it_closes(pg):
    """SweetAlert2 says nothing on the page: Force Location's willClose does (fccCloseHelpFor)."""
    pg.evaluate("() => window.__popup('fcc-t-popup')")
    pg.evaluate("() => document.querySelector('[data-fcc-help=\"t-popup\"]').click()")
    assert _up(pg) and _title(pg) == "❓ The popup"
    pg.evaluate("() => window.fccCloseHelpFor(document.getElementById('plainModal'))")
    assert _up(pg)
    pg.evaluate("() => window.fccCloseHelpFor(window.Swal.getPopup())")
    assert not _up(pg)


def test_a_questions_own_words_come_first(pg):
    """The help of a question on top opens on the question's section, then its window's words under
    the window's name; opened on the window itself, the window's words first and no name again."""
    def said():
        return pg.evaluate("() => Array.from(document.querySelectorAll('#fcc-help-view > *'))"
                           ".map((e) => e.className === 'fcc-help-sub' ? '# ' + e.innerText : e.innerText.trim().split('\\n')[0])")

    pg.evaluate("() => { window.__o = window.mountOverlay({ id: 'fcc-t-window', content: '<div><button>x</button><i data-t-part>p</i></div>' }); }")
    pg.evaluate("() => window.openHelp('t-window')")
    assert _title(pg) == "❓ The window"
    assert said()[:3] == ["The window, one.", "# Its part", "The part, one."]
    assert "# Its question" not in said() and "# The window" not in said()
    pg.keyboard.press("Escape")
    pg.evaluate("() => { window.__q = window.mountOverlay({ id: 'fcc-t-question', content: '<button>y</button>' }); }")
    pg.evaluate("() => window.openHelp('t-window')")
    assert _title(pg) == "❓ The window"
    assert said()[:6] == ["# Its question", "The question, one.", "# The window", "The window, one.", "# Its part", "The part, one."]


def test_a_windows_own_header_draws_a_plain_button(pg):
    """Just before its ✕, Hide or Close, where a question's ? sits in its corner."""
    html = pg.evaluate("() => ['fcc-t-panel', 'fcc-t-plain'].map((id) => window.fccHeaderHelpHtml(id))")
    assert html[1] == "" and html[0].startswith('<button type="button" class="fcc-help-btn fcc-help-head" data-fcc-help="t-panel"')
    assert 'aria-label="Help: how this window works"' in html[0]
    corner = pg.evaluate("() => window.fccCornerHelpHtml('fcc-t-panel')")
    assert 'class="fcc-help-btn fcc-help-corner"' in corner and "how this question works" in corner
