"""Derek's words on the finished print queue window (2026-12-24), each kept:

- "printing on computer room seems a bit odd": a label printer is named as a sentence names it,
  "the Computer room printer", by one rule on the page and in FCC.
- "Stating printing in todays look seems weird, as there isn't any reference to that other than in
  settings, which someone new might not understand": the two layouts are Standard and P-touch
  style, in the window as in Settings, and a place's preview says only what Layout changes.
- "export and overwried should be denoted as being together for the CSV exports": one frame.

Hermetic: the page's own modules in `isolated_page`, so it runs under --offline.
"""
from __future__ import annotations

import pytest

import config_schema
import label_jobs
import label_sources
from print_queue_page_harness import PREVIEW, WINDOW, _lab, no_errors, queue_page

NAMES = [("Computer room", "the Computer room printer"), ("Office printer", "the Office printer"),
         ("Derek's printer", "Derek's printer"), ("Derek\u2019s", "Derek\u2019s printer"),
         ("The big one", "The big one printer"), ("my Brother", "my Brother printer"),
         ("Printer 2", "the Printer 2"), ("PT-P710BT", "the PT-P710BT printer"),
         ("Imprinter", "the Imprinter printer"), ("  Kitchen ", "the Kitchen printer"), ("", "a label printer")]


def test_a_label_printer_is_named_as_a_sentence_names_it_on_the_page_and_in_fcc(isolated_page):
    page = queue_page(isolated_page, open_=False)
    said = page.evaluate("(names) => names.map((n) => window.fccLabelJobs.thePrinter(n))", [n for n, _ in NAMES])
    assert said == [want for _, want in NAMES]
    assert [label_jobs.the_printer(n) for n, _ in NAMES] == [want for _, want in NAMES]
    assert (page.evaluate("() => window.fccLabelJobs.thePrinter(null)"), label_jobs.the_printer(None)) == ("a label printer",) * 2


def test_the_windows_layouts_are_the_settings_by_the_same_names(isolated_page):
    page = queue_page(isolated_page)
    shown = page.evaluate("() => Array.from(document.getElementById('queue-look').options).map((o) => [o.value, o.textContent])")
    assert shown == [[code, name] for name, code in label_sources._LOOK_OF.items()] == [["r", "Standard"], ["copy", "P-touch style"]]
    assert config_schema.get_field("label_look").choices == [name for _, name in shown]
    assert page.inner_text("label[for=queue-look]").split("\n")[0].strip() == "Layout"


def test_a_places_preview_says_what_layout_changes(isolated_page):
    page = queue_page(isolated_page, [{"id": "SHELF-1", "type": "location", "display": "Shelf 1"}],
                      labels=[_lab("location:SHELF-1", kind="location", qr="LOC:SHELF-1")])
    assert "Layout changes spool and filament labels only." in page.inner_text(PREVIEW)
    assert "look" not in page.inner_text(WINDOW).lower()
    no_errors(page)


@pytest.mark.parametrize("size, rows", [
    ((1300, 900), [["\U0001f5d1\ufe0f Clear", "\U0001f9f5 Multi-spool\u2026", "CSV", "Print"]]),
    ((390, 844), [["\U0001f5d1\ufe0f Clear", "CSV"], ["\U0001f9f5 Multi-spool\u2026", "Print"]]),
    ((360, 740), [["\U0001f5d1\ufe0f Clear", "CSV"], ["\U0001f9f5 Multi-spool\u2026", "Print"]])])
def test_export_and_overwrite_are_one_frame_and_the_foot_keeps_its_rows(isolated_page, size, rows):
    page = queue_page(isolated_page, [{"id": 57, "type": "spool", "display": "#57"}], size=size)
    frame = page.locator(".fcc-pq-foot [role=group]")
    assert frame.count() == 1 and frame.get_attribute("aria-label") == "P-touch CSV files"
    assert frame.locator("#btn-queue-send").count() == 1 and frame.locator("#chk-overwrite-csv").count() == 1
    assert frame.locator("button, input").count() == 2
    assert page.inner_text("#btn-queue-send") == "\U0001f4c4 Export CSV"
    got = page.evaluate("""() => { const out = [];
        Array.from(document.querySelectorAll('.fcc-pq-foot > *')).map((e) => [e, e.getBoundingClientRect()]).filter(([e, r]) => r.width && r.height && !e.matches('.fcc-pq-grow'))
            .sort((a, b) => (Math.abs(a[1].top + a[1].height / 2 - b[1].top - b[1].height / 2) > 12 ? a[1].top - b[1].top : a[1].left - b[1].left))
            .forEach(([e, r]) => { const mid = r.top + r.height / 2; const name = e.matches('.fcc-pq-csv') ? 'CSV' : e.matches('[data-pq-print]') ? 'Print' : e.innerText.trim();
                const row = out.find((x) => Math.abs(x.mid - mid) <= 12); if (row) row.names.push(name); else out.push({ mid, names: [name] }); });
        return out.map((x) => x.names); }""")
    assert got == rows
    no_errors(page)
