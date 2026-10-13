"""Contractor UX sprint (2026-10-12): the walkthrough-critical behaviors.

REQ-1 Hand-entered Wall A feeds the estimate like confirmed scan values,
      recorded as entered by hand, without overwriting verified values.
REQ-2 No screen claims something false about storage or simulation.
REQ-3 Measuring by hand is one click from the start of Measure.
REQ-4 Schedule, Customers, and Reports are in the main navigation.
REQ-5 The job page shows the steps in order and one primary next action.
REQ-6 The job page shows the customer and how to give them portal access.
REQ-7 Admin separates the business from the system.
Traceability: docs/ux/2026-10-12-contractor-ux-audit.md section 5.
"""
from __future__ import annotations

from decimal import Decimal

from tests.conftest import CSRF
from webapp.services.jobs import DbStore

HTMX = {"HX-Request": "true"}


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def _hand(client, slug, key, value, unit="ft", label=""):
    return client.post(f"/jobs/{slug}/measure/manual", headers=HTMX, data={
        "_csrf": CSRF, "key": key, "value": value, "unit": unit, "label": label})


# --- REQ-1 ---------------------------------------------------------------------

def test_hand_entered_wall_a_builds_the_estimate(app, admin_client):
    store = _store(app)
    view = store.create_job("Tape measure job", "QA", "97201")
    store.db.commit()
    assert _hand(admin_client, view.slug, "wall_a.length", "12").status_code == 200
    review = _hand(admin_client, view.slug, "wall_a.height", "8").get_data(as_text=True)
    assert "Wall A length ready" in review and "Wall A height ready" in review
    response = admin_client.post(
        f"/jobs/{view.slug}/measure/apply", data={"_csrf": CSRF})
    assert response.status_code == 302
    store.db.expire_all()
    fresh = store.get(view.slug)
    items = fresh.row.work_items
    assert len(items) == 1 and items[0].name == "Wall A (measured by hand)"
    by_key = {m.key: m for m in fresh.measurements}
    assert by_key["wall_a.length"].value == Decimal("12")
    assert by_key["wall_a.length"].source.startswith("manual:")
    assert by_key["wall_a.length"].verification_status == "confirmed"
    assert fresh.rollup.material_cost > 0


def test_hand_entry_for_the_estimate_must_be_in_feet(app, admin_client):
    store = _store(app)
    view = store.create_job("Inches", "QA", "97201")
    store.db.commit()
    html = _hand(admin_client, view.slug, "wall_a.length", "144", unit="in").get_data(as_text=True)
    assert "entered in feet" in html
    store.db.expire_all()
    assert store.get(view.slug).measurements == []


def test_hand_entry_never_overwrites_a_confirmed_value(app, admin_client):
    store = _store(app)
    view = store.create_job("Already measured", "QA", "97201")
    store.simulate_scan(view)
    store.confirm_measurement(view, "wall_a.length")
    store.db.commit()
    before = {m.key: m.value for m in store.get(view.slug).measurements}["wall_a.length"]
    html = _hand(admin_client, view.slug, "wall_a.length", "99").get_data(as_text=True)
    assert "already recorded and confirmed" in html
    store.db.expire_all()
    after = {m.key: m.value for m in store.get(view.slug).measurements}["wall_a.length"]
    assert after == before


def test_a_note_measurement_stays_out_of_the_estimate(app, admin_client):
    store = _store(app)
    view = store.create_job("Notes only", "QA", "97201")
    store.db.commit()
    _hand(admin_client, view.slug, "", "9.5", label="Garage opening width")
    store.db.expire_all()
    fresh = store.get(view.slug)
    assert [m.key for m in fresh.measurements] == ["manual.1"]
    html = admin_client.get(f"/jobs/{view.slug}/measure/").get_data(as_text=True)
    assert "Wall A length still needed" in html


def test_scanned_wall_keeps_its_scanned_name(app, admin_client):
    store = _store(app)
    view = store.create_job("Scanned", "QA", "97201")
    store.simulate_scan(view)
    store.confirm_measurement(view, "wall_a.length")
    store.confirm_measurement(view, "wall_a.height")
    store.db.commit()
    admin_client.post(f"/jobs/{view.slug}/measure/apply", data={"_csrf": CSRF})
    store.db.expire_all()
    assert store.get(view.slug).row.work_items[0].name == "Wall A (scanned)"


# --- REQ-2 and REQ-3 -----------------------------------------------------------

def test_no_false_claims_on_new_job_and_measure(admin_client):
    new_job = admin_client.get("/jobs/new").get_data(as_text=True)
    assert "demo memory only" not in new_job
    assert "will not survive a restart" not in new_job
    measure = admin_client.get("/jobs/kitchen-smith/measure/?state=capability").get_data(as_text=True)
    assert "later subsystem" not in measure
    assert "plug in here later" not in measure
    permission = admin_client.get(
        "/jobs/kitchen-smith/measure/state/permission", headers=HTMX).get_data(as_text=True)
    assert "stay\n    on this device" not in permission and "stay on this device" not in permission


def test_measure_starts_with_hand_entry(admin_client):
    html = admin_client.get(
        "/jobs/kitchen-smith/measure/state/capability", headers=HTMX).get_data(as_text=True)
    first_button = html.index("<button")
    assert html.index("Enter measurements by hand") > first_button
    assert html.index("Enter measurements by hand") < html.index("Preview a room scan (simulated)")
    assert "btn btn-primary" in html[first_button:html.index("Enter measurements by hand")]
