"""Group 66.10, call 6 (Derek, 2026-12-05): Edit Spool's list of Prusament's values offers
the tags Prusament's material words imply.

(b) Each tag of his (Spoolman's Filament Attributes list) that Prusament's material words
name and the filament lacks is a ticked row, an addition only. (c) A word of the material
that is neither its type nor one of his tags (Prusament's range has Tungsten 75%, Magnetite
40%, Recycled, 1010, 95A, Space Grade) is an unticked "+ Tungsten 75% (new tag)" row; a
word close to one of his tags offers his instead (validateNewChoice), unticked. "Put ticked
values in the form" adds each as a chip; a new tag's chip is marked new and joins
Spoolman's list only at Save (Group 48.4's rule: refused, nothing is saved and the status
line says why), never the moment it appears. The row's ✕ takes the chips back.

Derek: "using prusament QR codes is the go to standard for new prusament spools, as well
as new filaments I don't already own, so we may see some new tags there, or the parcer
might have issues if it's a meterial it's not seen before."

Hermetic, on the list's harness (test_prusament_offer_66_10.py), under --offline. Base
proof: 7 of the 8 cases fail on 01e0709a (no tag rows); test_a_too_short_word_is_no_tag
passes there, as a page with no tag rows has no "CF" row either.
"""
from __future__ import annotations

import copy

from test_prusament_offer_66_10 import COUNT_GETS, TEMPLATE, _apply, _clear_row, _details, _fields, _offer, _scan
from test_vendor_merge_page_66_9 import _save_n
from test_wizard_label_status_58_5 import wizard  # noqa: F401  (the fixture)

ADD_CHOICE = "/api/external/fields/add_choice"
CHIPS = "#chip-container-fil-filament_attributes .dynamic-chip[data-selected='true']"


def _tags_fields(*tags):
    fields = _fields()
    fields["fields"]["filament"].append(
        {"entity_type": "filament", "field_type": "choice", "key": "filament_attributes",
         "name": "Filament Attributes", "order": 3, "multi_choice": True, "choices": list(tags)})
    return fields


def _open_tags(page, tags=("Blend", "Carbon Fiber", "Matte"), material="PC", held=("Blend",),
               qr_material="PC Blend Carbon Fiber"):
    template = dict(copy.deepcopy(TEMPLATE), material=qr_material)
    _open_with_fields(page, template, material, list(held), _tags_fields(*tags))


def _open_with_fields(page, template, material, held, fields):
    page.evaluate(COUNT_GETS)
    page.evaluate("""(a) => Object.assign(window.__answers, a)""", {
        "/api/external/fields": fields,
        "/api/external/vendors": {"success": True, "vendors": [{"id": 9, "name": "Prusament", "extra": {}}]},
        "/api/spool_details": _details(None, {"filament_attributes": held}, material=material),
        "/api/prusament/linked_spools": {"success": True, "spool_id": "17705", "spool_hash": "abc123def0",
                                          "spools": []},
        "/api/external/search": {"success": True, "results": [template]},
    })
    page.evaluate("() => { window.openEditWizard(57); }")
    page.wait_for_function("() => wizardState.mode === 'edit_spool'"
                           " && !!document.getElementById('chip-container-fil-filament_attributes')"
                           " && document.getElementById('wiz-fil-color_name').value !== ''"
                           " && !document.getElementById('btn-wiz-submit').disabled")


def _rows(page):
    return {r["key"]: r for r in _offer(page)["rows"]}


def _chips(page):
    return page.evaluate("(s) => Array.from(document.querySelectorAll(s)).map((c) => ({ value: c.getAttribute('data-value'),"
                         " isNew: c.getAttribute('data-new') === '1' }))", CHIPS)


def _only(page, *keys):
    page.evaluate("""(keys) => document.querySelectorAll('#wiz-spool-prusa-offer [data-offer-row]').forEach((r) => {
        const cb = r.querySelector('input[type=checkbox]');
        if (!cb) return;
        const want = keys.includes(r.getAttribute('data-offer-row'));
        if (cb.checked !== want) cb.click();
    })""", list(keys))


def _posts_to(page, url):
    return page.evaluate("(u) => window.__posts.filter((p) => p.url === u).map((p) => p.body)", url)


def _order(page):
    return page.evaluate("() => window.__posts.map((p) => p.url)")


def test_a_tag_the_material_names_that_the_filament_lacks_is_a_ticked_row(wizard):  # noqa: F811
    _open_tags(wizard)
    _scan(wizard)
    rows = _rows(wizard)
    assert ("tag:Carbon Fiber" in rows and rows["tag:Carbon Fiber"]["kind"] == "add"
            and rows["tag:Carbon Fiber"]["checked"]), rows
    assert "tag:Blend" not in rows, rows                     # it has that one already
    assert "+ Carbon Fiber" in rows["tag:Carbon Fiber"]["text"], rows
    assert not [k for k in rows if k.startswith("newtag:")], rows


def test_put_in_the_form_adds_the_chip_and_save_sends_it(wizard):  # noqa: F811
    _open_tags(wizard)
    _scan(wizard)
    _only(wizard, "tag:Carbon Fiber")
    _apply(wizard)
    assert [c["value"] for c in _chips(wizard)] == ["Blend", "Carbon Fiber"]
    assert not any(c["isNew"] for c in _chips(wizard))
    body = _save_n(wizard, 1)
    assert body["filament_data"]["extra"]["filament_attributes"] == ["Blend", "Carbon Fiber"], body["filament_data"]
    assert _posts_to(wizard, ADD_CHOICE) == []                # one of his: nothing to add to the list


def test_the_rows_x_takes_the_chip_back(wizard):  # noqa: F811
    _open_tags(wizard)
    _scan(wizard)
    _only(wizard, "tag:Carbon Fiber")
    _apply(wizard)
    assert [c["value"] for c in _chips(wizard)] == ["Blend", "Carbon Fiber"]
    _clear_row(wizard)
    assert [c["value"] for c in _chips(wizard)] == ["Blend"]


def test_a_word_that_isnt_one_of_his_tags_is_an_unticked_new_tag_row(wizard):  # noqa: F811
    _open_tags(wizard, material="PETG", held=(), qr_material="PETG Tungsten 75%")
    _scan(wizard)
    rows = _rows(wizard)
    row = rows.get("newtag:Tungsten 75%")
    assert row and row["kind"] == "new" and not row["checked"], rows
    assert "+ Tungsten 75%" in row["text"] and "new tag" in row["text"], row


def test_a_new_tag_joins_spoolmans_list_only_at_save(wizard):  # noqa: F811
    _open_tags(wizard, material="PETG", held=(), qr_material="PETG Tungsten 75%")
    _scan(wizard)
    _only(wizard, "newtag:Tungsten 75%")
    _apply(wizard)
    assert _chips(wizard) == [{"value": "Tungsten 75%", "isNew": True}]
    assert _posts_to(wizard, ADD_CHOICE) == []               # not the moment its chip appears
    body = _save_n(wizard, 1)
    assert _posts_to(wizard, ADD_CHOICE) == [{"entity_type": "filament", "key": "filament_attributes",
                                              "new_choice": "Tungsten 75%"}]
    order = _order(wizard)
    assert order.index(ADD_CHOICE) < order.index("/api/edit_spool_wizard"), order
    assert body["filament_data"]["extra"]["filament_attributes"] == ["Tungsten 75%"], body["filament_data"]
    assert _chips(wizard) == [{"value": "Tungsten 75%", "isNew": False}]     # one of the list's now


def test_a_new_tag_spoolman_refuses_stops_the_save_and_says_why(wizard):  # noqa: F811
    _open_tags(wizard, material="PETG", held=(), qr_material="PETG Tungsten 75%")
    _scan(wizard)
    _only(wizard, "newtag:Tungsten 75%")
    _apply(wizard)
    wizard.evaluate("(u) => { window.__answers[u] = { success: false, msg: 'database is locked' }; }", ADD_CHOICE)
    wizard.evaluate("() => { window.wizardSubmit(); }")
    wizard.wait_for_function("() => /Tungsten 75%/.test(document.getElementById('wiz-status-msg').textContent)")
    assert "database is locked" in wizard.locator("#wiz-status-msg").inner_text()
    wizard.wait_for_function("() => wizardState.saving == null")
    assert _posts_to(wizard, "/api/edit_spool_wizard") == []


def test_a_word_close_to_one_of_his_tags_offers_his_unticked(wizard):  # noqa: F811
    _open_tags(wizard, material="PC", held=(), qr_material="PC Carbon Fibre")
    _scan(wizard)
    rows = _rows(wizard)
    row = rows.get("tag:Carbon Fiber")
    assert row and row["kind"] == "add" and not row["checked"], rows
    assert "Carbon Fibre" in row["text"], row                # says what Prusament wrote
    assert not [k for k in rows if k.startswith("newtag:")], rows
    _only(wizard, "tag:Carbon Fiber")
    _apply(wizard)
    assert _chips(wizard) == [{"value": "Carbon Fiber", "isNew": False}]


def test_a_too_short_word_is_no_tag(wizard):  # noqa: F811
    """validateNewChoice's floor (3 characters): "CF" would be refused as a choice."""
    _open_tags(wizard, material="PETG", held=(), qr_material="PETG CF")
    _scan(wizard)
    assert not [k for k in _rows(wizard) if k.startswith(("newtag:", "tag:"))], _rows(wizard)
    assert wizard.evaluate("window.__errors") == []
