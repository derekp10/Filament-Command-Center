"""Group 66.10, call 5 (b) (Derek, 2026-12-05): Edit Spool's list of Prusament's values
offers the filament's Purchase Link too.

A blank one is a ticked fill, a different one an unticked overwrite showing both. Derek's
reason: Prusa's spools now carry NFC tags, so an older filament may still link to the store
page of the version without one, and an old link may stop working one day. Only the store
page Prusament's page links to (the reader's `purchase_link`),
never the QR's own page. The wizard hides the filament's Purchase Link box (Group 10.4), so
the row carries the value to Save in a hidden box of its own (#wiz-fil-purchase-carry):
"Put ticked values in the form" puts it there, SAVE CHANGES sends it as the filament's
`purchase_url`, the row's ✕ takes it back, and after a Save that carried it and got no
answer FCC could read the take-back goes out as a clear (the list's F2 rule).

Hermetic, on the list's harness (test_prusament_offer_66_10.py), so it runs under
--offline. Base proof: on 62a5d524 (no purchase link row) 7 of the 10 cases fail; the
other 3 (the same store page, no store link, a Save without Apply) hold that the row isn't
listed or sent when it shouldn't be, which a page with no row passes too.
"""
from __future__ import annotations

from test_prusament_offer_66_10 import APPLY, TEMPLATE, _apply, _clear_row, _offer, _open, _posts, _scan
from test_review5_wizard_66_9 import SENTINEL
from test_vendor_merge_page_66_9 import LOST_ANSWER, _save_n
from test_wizard_label_status_58_5 import wizard  # noqa: F401  (the fixture)

STORE = TEMPLATE["purchase_link"]            # the store page Prusament's page links to
OLD = "https://www.prusa3d.com/product/prusament-pla-galaxy-black-old/"


def _rows(page):
    return {r["key"]: r for r in _offer(page)["rows"]}


def _only_purchase(page):
    """Untick every row but the purchase link's, so Apply puts in that one alone."""
    page.evaluate("""() => document.querySelectorAll('#wiz-spool-prusa-offer [data-offer-row]').forEach((r) => {
        const cb = r.querySelector('input[type=checkbox]');
        if (!cb) return;
        const want = r.getAttribute('data-offer-row') === 'extra.purchase_url';
        if (cb.checked !== want) cb.click();
    })""")


def test_a_blank_purchase_link_is_a_ticked_fill_of_the_store_page(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    row = _rows(wizard)["extra.purchase_url"]
    assert (row["kind"], row["checked"]) == ("fill", True), row
    assert STORE in row["text"] and "prusament.com/spool" not in row["text"], row
    assert "Purchase" in row["text"], row
    assert _posts(wizard) == []                       # nothing is written before Save


def test_a_different_purchase_link_is_an_unticked_overwrite_showing_both(wizard):  # noqa: F811
    _open(wizard, filament_extra={"purchase_url": OLD})
    _scan(wizard)
    row = _rows(wizard)["extra.purchase_url"]
    assert (row["kind"], row["checked"]) == ("overwrite", False), row
    assert OLD in row["text"] and STORE in row["text"], row


def test_the_same_store_page_isnt_listed(wizard):  # noqa: F811
    _open(wizard, filament_extra={"purchase_url": STORE.rstrip("/")})     # a slash apart: the same page
    _scan(wizard)
    assert "extra.purchase_url" not in _rows(wizard), _rows(wizard)


def test_a_page_with_no_store_link_offers_none(wizard):  # noqa: F811
    """Never the QR's own page in its place."""
    _open(wizard, template=dict(TEMPLATE, purchase_link=None))
    _scan(wizard)
    rows = _rows(wizard)
    assert rows and "extra.purchase_url" not in rows, rows


def test_put_in_the_form_then_save_sends_it_as_the_filaments(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    _only_purchase(wizard)
    _apply(wizard)
    o = _offer(wizard)
    assert _rows(wizard)["extra.purchase_url"]["applied"], o
    assert "Purchase" in o["words"] and "SAVE CHANGES" in o["words"], o
    assert wizard.evaluate("() => wizardState.isDirty") is True
    assert _posts(wizard) == []
    body = _save_n(wizard, 1)
    assert body["filament_data"]["extra"]["purchase_url"] == STORE, body["filament_data"]
    # Landed: the filament holds it now, so the list no longer offers it.
    wizard.wait_for_function(
        "() => !document.querySelector(\"#wiz-spool-prusa-offer [data-offer-row='extra.purchase_url']\")")


def test_a_save_without_putting_it_in_sends_none(wizard):  # noqa: F811
    _open(wizard, filament_extra={"purchase_url": OLD})
    _scan(wizard)
    body = _save_n(wizard, 1)
    assert "purchase_url" not in (body["filament_data"].get("extra") or {}), body["filament_data"]


def test_the_rows_x_takes_it_back_before_save(wizard):  # noqa: F811
    _open(wizard)
    _scan(wizard)
    _only_purchase(wizard)
    _apply(wizard)
    _clear_row(wizard)
    assert wizard.evaluate("() => document.getElementById('wiz-fil-purchase-carry').value") == ""
    body = _save_n(wizard, 1)
    assert "purchase_url" not in (body["filament_data"].get("extra") or {}), body["filament_data"]


def test_a_take_back_after_a_lost_answer_clears_it(wizard):  # noqa: F811
    """The Save that carried it may have written it: the next Save clears it (the list's
    F2 rule), as a box's take-back does."""
    _open(wizard)
    _scan(wizard)
    _only_purchase(wizard)
    _apply(wizard)
    wizard.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; }", LOST_ANSWER)
    assert _save_n(wizard, 1)["filament_data"]["extra"]["purchase_url"] == STORE
    wizard.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = {success: true, spool_id: 57}; }")
    _clear_row(wizard)
    assert _save_n(wizard, 2)["filament_data"]["extra"]["purchase_url"] == SENTINEL


def test_a_take_back_after_a_lost_answer_puts_the_old_link_back(wizard):  # noqa: F811
    _open(wizard, filament_extra={"purchase_url": OLD})
    _scan(wizard)
    wizard.locator("#wiz-spool-prusa-offer [data-offer-row='extra.purchase_url'] input[type=checkbox]").check()
    _only_purchase(wizard)
    _apply(wizard)
    wizard.evaluate("(a) => { window.__answers['/api/edit_spool_wizard'] = a; }", LOST_ANSWER)
    assert _save_n(wizard, 1)["filament_data"]["extra"]["purchase_url"] == STORE
    wizard.evaluate("() => { window.__answers['/api/edit_spool_wizard'] = {success: true, spool_id: 57}; }")
    _clear_row(wizard)
    assert _save_n(wizard, 2)["filament_data"]["extra"]["purchase_url"] == OLD


def test_the_carry_box_starts_empty_in_every_other_wizard(wizard):  # noqa: F811
    _open(wizard, filament_extra={"purchase_url": OLD})
    assert wizard.evaluate("() => document.getElementById('wiz-fil-purchase-carry').value") == OLD
    wizard.evaluate("() => { window.openWizardModal(); }")          # the plain Add, reset
    wizard.wait_for_function("() => wizardState.mode !== 'edit_spool'")
    assert wizard.evaluate("() => document.getElementById('wiz-fil-purchase-carry').value") == ""
    assert wizard.locator(APPLY).count() == 0
    assert wizard.evaluate("window.__errors") == []
