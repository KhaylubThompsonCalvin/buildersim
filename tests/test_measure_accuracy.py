"""Photo measurement accuracy from the contractor's own tape checks (2026-10-15).

The owner reopened camera measurement as the most important feature. Its accuracy has only been shown on rendered
images; real proof is a tape measure. Instead of a separate lab test, every time the contractor corrects a photo
measurement with a tape, the app keeps the pair, so the record of accuracy grows from real use.

REQ-MA1 Correcting a photo-measured value with "checked with a tape measure" records the photo value, the tape value,
        the error and the percent error, the method, and the confidence the photo measurement had.
REQ-MA2 Corrections of non-photo measurements, or without the tape box, record nothing.
REQ-MA3 The summary per method: number of checks, typical (median) absolute percent error, and how many fell within 2%.
REQ-MA4 The Measure page shows the record (or says there are no tape checks yet); the photo edit form offers the box.
"""
from __future__ import annotations

from decimal import Decimal

from tests.conftest import CSRF
from webapp.models import MeasureCheck, Measurement
from webapp.services import accuracy
from webapp.services.jobs import DbStore


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def _photo_measurement(app, key="door_w", value="3.10", method="photo_marker_plane", confidence="medium"):
    store = _store(app)
    view = store.get("kitchen-smith")
    store.add_manual_measurement(view, label="Door width", value=Decimal(value), unit="ft")
    m = store.db.query(Measurement).filter_by(job_id=view.row.id).order_by(Measurement.id.desc()).first()
    m.key, m.method, m.confidence, m.source, m.verification_status = key, method, confidence, "api:photo-marker", "unverified"
    store.db.commit()
    return key


def test_tape_check_on_a_photo_measurement_is_recorded(app, admin_client):
    key = _photo_measurement(app)
    r = admin_client.post(f"/jobs/kitchen-smith/measure/edit/{key}", data={"_csrf": CSRF, "value": "3.00", "tape_checked": "yes"})
    assert r.status_code in (200, 302)
    c = _store(app).db.query(MeasureCheck).one()
    assert (c.photo_value, c.tape_value, c.unit, c.method, c.confidence) == ("3.10", "3.00", "ft", "photo_marker_plane", "medium")
    assert Decimal(c.error) == Decimal("0.10") and Decimal(c.error_pct) == Decimal("3.33")


def test_no_record_without_the_box_or_for_manual_values(app, admin_client):
    key = _photo_measurement(app)
    admin_client.post(f"/jobs/kitchen-smith/measure/edit/{key}", data={"_csrf": CSRF, "value": "3.00"})
    key2 = _photo_measurement(app, key="wall_h", method="manual")
    admin_client.post(f"/jobs/kitchen-smith/measure/edit/{key2}", data={"_csrf": CSRF, "value": "8.00", "tape_checked": "yes"})
    assert _store(app).db.query(MeasureCheck).count() == 0


def test_summary_per_method(app):
    db = _store(app).db
    for photo, tape in (("3.06", "3.00"), ("2.97", "3.00"), ("6.30", "6.00")):
        db.add(MeasureCheck(job_id=None, measurement_key="k", label="x", method="photo_marker_plane", photo_value=photo,
                            tape_value=tape, unit="ft", error=str(Decimal(photo) - Decimal(tape)),
                            error_pct=str(accuracy.pct(Decimal(photo), Decimal(tape))), confidence="medium"))
    db.commit()
    s = accuracy.summary(db)["photo_marker_plane"]
    assert s["checks"] == 3 and s["within_2pct"] == 2   # 2.00% counts as within 2% and s["median_abs_pct"] == Decimal("2.00")


def test_measure_page_and_edit_form(app, admin_client):
    key = _photo_measurement(app)
    page = admin_client.get("/jobs/kitchen-smith/measure/").get_data(as_text=True)
    assert "No tape checks yet" in page
    form = admin_client.get(f"/jobs/kitchen-smith/measure/edit/{key}", headers={"HX-Request": "true"}).get_data(as_text=True)
    assert 'name="tape_checked"' in form
    admin_client.post(f"/jobs/kitchen-smith/measure/edit/{key}", data={"_csrf": CSRF, "value": "3.00", "tape_checked": "yes"})
    page = admin_client.get("/jobs/kitchen-smith/measure/").get_data(as_text=True)
    assert "1 tape check" in page and "3.33%" in page
