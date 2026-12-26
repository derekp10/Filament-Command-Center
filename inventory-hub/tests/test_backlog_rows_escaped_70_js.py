"""Group 70.4 (c): the 🏷️ Label Backlog's rows escape Spoolman's free text, under
node's `vm`: the REAL inv_core.js and inv_backlog.js.

fetchBacklog put a filament's brand, material and colour name into the row's HTML
raw: in its `data-display` (which Queue Selected reads back), its `title` and its
text. A name holding markup ("Robin's <Egg> & Co") made real elements and lost its
words (Group 58's card rule, `tests/test_card_free_text_escaped_js.py`, never
reached this list). Each is escaped where it is put in now, with window.escHtml.

Base proof (b9d62439): the test fails there.
"""
from __future__ import annotations

import json

from test_core1_return_ejectall_js import pytestmark, run_js  # noqa: F401  (pytestmark: skip without node)

# ui_builder.js: a row's Mark Printed names its type through SpoolCardBuilder.jsArg (71.2).
MODULES = ["inv_core.js", "ui_builder.js", "inv_backlog.js"]

ITEM = {"type": "spool", "id": 57, "registered": "2026-01-02T03:04:05Z",
        "filament": {"material": "PLA", "vendor": {"name": "Robin's <Egg> & Co"},
                     "name": '<img src=x onerror=alert(1)> "Big"', "color_hex": "ff0000"}}


def test_a_backlog_row_draws_spoolmans_names_as_text(tmp_path):
    res = run_js(tmp_path, MODULES, """
window.__respond = (url) => url.startsWith('/api/print_queue/pending')
  ? { body: { success: true, items: [%s] } } : null;
window.fetchBacklog();
await __settle(80);
return { html: document.getElementById('backlog-list').innerHTML };
""" % json.dumps(ITEM))
    assert res["unhandled"] == [], res["unhandled"]
    html = res["html"]
    assert "#57" in html, html
    assert "<img" not in html and "<Egg>" not in html, html
    words = ("Robin&#39;s &lt;Egg&gt; &amp; Co - PLA - &lt;img src=x onerror=alert(1)&gt; "
             "&quot;Big&quot;")
    assert f'data-display="{words}"' in html, html
    assert f'title="{words}"' in html, html
    assert html.count(words) == 3, html
