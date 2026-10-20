"""Printable job sheet (brother pilot, 2026-10-15).

The design partner's crew works from paper: one printed sheet per job carries the scope,
the measurements each item was priced from, the field steps as tick boxes, and the pick
list, so the crew never needs the app on site.

REQ-JS1 /jobs/<slug>/job-sheet shows the job, the client, the site, each work item with the
        measurements it was priced from, its field steps as tick boxes, and its pick list.
REQ-JS2 The sheet carries no prices (crews see quantities, never money) and no app chrome
        when printed; it has lines for notes, sign-off, and the date.
REQ-JS3 Only the contractor (admin) can open it; the estimate links to it.
REQ-JS4 An item added later is repriced on save, so its steps and pick list print at once.
"""
from __future__ import annotations

import re

from webapp.services.jobs import DbStore


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def test_sheet_has_scope_measurements_steps_and_pick_list(app, admin_client):
    html = admin_client.get("/jobs/kitchen-smith/job-sheet").get_data(as_text=True)
    assert "Job sheet" in html and "Kitchen remodel - Smith" in html and "Smith" in html and "97201" in html
    assert "North wall" in html and "Slab patch" in html
    assert re.search(r"length\D{0,40}20 ft", html, re.I), "measurements the item was priced from, with units"
    assert re.search(r"spacing\D{0,40}16 in", html, re.I), "a unit-less input takes its unit from its key (spacing_in)"
    steps = _store(app).assembly("framing.wall.interior").steps
    assert steps and steps[0] in html
    assert html.count('class="box"') >= len(steps)
    assert "Pick list" in html


def test_sheet_has_no_prices_and_prints_without_app_chrome(admin_client):
    html = admin_client.get("/jobs/kitchen-smith/job-sheet").get_data(as_text=True)
    assert "$" not in html
    assert "@media print" in html and "no-print" in html
    for word in ("Notes", "Signed off by", "Date"):
        assert word in html


def test_only_the_contractor_opens_it_and_the_estimate_links_to_it(app, admin_client):
    assert app.test_client().get("/jobs/kitchen-smith/job-sheet").status_code in (302, 401, 403)
    est = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    assert "/jobs/kitchen-smith/job-sheet" in est


def test_an_item_added_later_is_repriced_and_prints_its_pick_list(app, admin_client):
    store = _store(app)
    view = store.create_job("Deck - Lee", "Lee", "97202")
    store.add_work_item(view, "framing.wall.interior", "Shed wall", {"length_ft": 8, "height_ft": 8, "spacing_in": 16})
    store.db.commit()
    html = admin_client.get(f"/jobs/{view.slug}/job-sheet").get_data(as_text=True)
    assert "Shed wall" in html and store.assembly("framing.wall.interior").steps[0] in html
    assert "2x4x8 SPF stud" in html, "adding an item reprices, so its pick list prints at once"


def test_sheet_names_the_install_guide_each_item_follows(app, admin_client):
    """REQ-JS5 An item from a sourced pack prints its sources (publisher, title, link) so the crew can
    open the manufacturer's install guide."""
    import pathlib

    from engine.packs import load_pack
    pack = load_pack(pathlib.Path(__file__).parent / "fixtures" / "sourced_packs" / "good_roof.yaml")
    app.extensions["packs"][pack.id] = pack
    store = _store(app)
    view = store.create_job("Roof - Diaz", "Diaz", "97203")
    store.add_work_item(view, pack.id, "Main roof", {"roof_sf": 1800})
    store.db.commit()
    html = admin_client.get(f"/jobs/{view.slug}/job-sheet").get_data(as_text=True)
    assert "Install guide" in html and "Example Co" in html and "Example shingle install guide" in html
    assert 'href="https://example.com/guide"' in html
    assert 'attr(href)' in html, "printed sheets spell out the guide's address (paper cannot be clicked)"


def test_a_real_trade_pack_prints_its_guides_and_no_empty_links(app, admin_client):
    store = _store(app)
    view = store.create_job("Porch door - Kim", "Kim", "97204")
    store.add_work_item(view, "doors.exterior_prehung", "Back door", {"door_count": 1, "crew_hours_per_door": 4})
    store.db.commit()
    html = admin_client.get(f"/jobs/{view.slug}/job-sheet").get_data(as_text=True)
    assert "JELD-WEN" in html and "Measured or counted on site" in html
    assert 'href=""' not in html


def test_pick_list_uses_material_names_and_units_and_crew_hours_stay_off_the_sheet(app, admin_client):
    """Found by looking at the printed sheet (2026-10-15): codes and '?' units, a labor input under
    Measurements, and tick boxes that collapsed to a bar inside the pick-list table."""
    store = _store(app)
    view = store.create_job("Roof - Ortiz", "Ortiz", "97206")
    store.add_work_item(view, "roofing.asphalt_shingle", "Main roof", {"roof_sf": 1968, "ridge_lf": 40, "crew_hours_per_square": 2.5})
    store.db.commit()
    html = admin_client.get(f"/jobs/{view.slug}/job-sheet").get_data(as_text=True)
    assert "Owens Corning Duration shingles" in html and "80 bundle" in html
    assert " ?<" not in html and "? </td>" not in html
    assert "Crew hours per square" not in html
    assert re.search(r"\.box\s*\{[^}]*width:\s*18px", html)
