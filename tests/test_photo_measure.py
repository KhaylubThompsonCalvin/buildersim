"""Photo measurement with a known-size reference (2026-10-12).

REQ-M1 Four tapped corners of a reference of known size fix the photo-to-surface
       mapping (planar homography); two tapped ends on that surface give a length.
REQ-M2 The server recomputes everything; bad taps (wrong order, outside the photo, tiny
       reference, beyond the horizon) are refused in plain words.
REQ-M3 Confidence is medium only near a reference of usable size; otherwise low. The
       result lands unverified as a Camera estimate, with its photo kept as evidence.
"""
from __future__ import annotations

import io
import json
import re
from decimal import Decimal

import pytest

from tests.conftest import CSRF
from webapp.models import JobPhoto
from webapp.services import photo_measure as pm
from webapp.services.jobs import DbStore

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"

#: A known projective camera: real wall inches -> image pixels (a tilted, angled view).
G = [3.1, 0.35, 140.0, 0.12, 2.9, 90.0, 0.0006, 0.0004, 1.0]


def _project(x, y):
    w = G[6] * x + G[7] * y + G[8]
    return ((G[0] * x + G[1] * y + G[2]) / w, (G[3] * x + G[4] * y + G[5]) / w)


def _plywood_corners():
    return [_project(0, 0), _project(48, 0), _project(48, 96), _project(0, 96)]


# --- REQ-M1 -------------------------------------------------------------------

def test_homography_recovers_a_known_length_under_perspective():
    r = pm.measure(corners=_plywood_corners(), ends=[_project(0, 100), _project(150, 100)],
                   image_w=1600, image_h=1200, reference="plywood")
    assert r.feet == Decimal("12.50")                # 150 in, exactly, despite the tilt


def test_vertical_and_diagonal_lengths():
    up = pm.measure(corners=_plywood_corners(), ends=[_project(60, 0), _project(60, 96)],
                    image_w=1600, image_h=1200, reference="plywood")
    assert up.feet == Decimal("8.00")
    diag = pm.measure(corners=_plywood_corners(), ends=[_project(0, 0), _project(36, 48)],
                      image_w=1600, image_h=1200, reference="plywood")
    assert diag.feet == Decimal("5.00")              # 3-4-5: 60 in


def test_custom_reference():
    corners = [_project(0, 0), _project(24, 0), _project(24, 24), _project(0, 24)]
    r = pm.measure(corners=corners, ends=[_project(0, 30), _project(30, 30)],
                   image_w=1600, image_h=1200, reference="custom", custom_w="24", custom_h="24")
    assert r.feet == Decimal("2.50")


# --- REQ-M2 -------------------------------------------------------------------

@pytest.mark.parametrize("corners,ends,match", [
    ([(100, 100), (100, 400), (400, 100), (400, 400)], [(0, 0), (50, 50)], "in order"),
    ([(100, 100), (2000, 100), (400, 400), (100, 400)], [(10, 10), (60, 60)], "outside the photo"),
    ([(100, 100), (105, 100), (105, 105), (100, 105)], [(10, 10), (60, 60)], "too small"),
    ([(100, 100), (400, 100), (400, 400), (100, 400)], [(10, 10), (12, 12)], "too close"),
    ([(100, 100), (400, 100), (400, 400)], [(10, 10), (60, 60)], "exactly 4"),
])
def test_bad_taps_are_refused(corners, ends, match):
    with pytest.raises(pm.PhotoMeasureError, match=match):
        pm.measure(corners=corners, ends=ends, image_w=1600, image_h=1200, reference="plywood")


def test_bad_custom_reference_is_refused():
    with pytest.raises(pm.PhotoMeasureError, match="6 to 240"):
        pm.reference_size("custom", "2", "300")


# --- REQ-M3 -------------------------------------------------------------------

def test_confidence_is_medium_near_the_reference_and_low_far_away():
    near = pm.measure(corners=_plywood_corners(), ends=[_project(0, 50), _project(90, 50)],
                      image_w=1600, image_h=1200, reference="plywood")
    far = pm.measure(corners=_plywood_corners(), ends=[_project(0, 50), _project(330, 50)],
                     image_w=1600, image_h=1200, reference="plywood")
    assert near.confidence == "medium" and far.confidence == "low"
    assert "reference sizes away" in far.explain


def test_a_small_reference_is_always_low_confidence():
    corners = [_project(0, 0), _project(8.5, 0), _project(8.5, 11), _project(0, 11)]
    r = pm.measure(corners=corners, ends=[_project(0, 5), _project(10, 5)],
                   image_w=1600, image_h=1200, reference="letter")
    assert r.confidence == "low" and "small reference" in r.explain


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def test_phone_photo_measurement_lands_unverified_with_its_photo(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    html = admin_client.post("/jobs/basement-chen/measure/phone-link",
                             data={"_csrf": CSRF}).get_data(as_text=True)
    token = re.search(r"/phone/([0-9a-f]{32}\.[A-Za-z0-9_\-]+)", html).group(1)
    phone = app.test_client()
    with phone.session_transaction() as s:
        s["_csrf"] = CSRF
    points = {"corners": _plywood_corners(), "ends": [_project(0, 50), _project(120, 50)],
              "image_w": 1600, "image_h": 1200, "reference": "plywood"}
    r = phone.post(f"/phone/{token}/photo-measure", headers={"Accept": "application/json"}, data={
        "_csrf": CSRF, "kind": "wall", "number": "2", "part": "length",
        "points": json.dumps(points), "photo": (io.BytesIO(JPEG), "p.jpg")})
    body = r.get_json()
    assert body["ok"] is True and "10.00 ft" in body["sent"]
    view = _store(app).get("basement-chen")
    m = {x.key: x for x in view.measurements}["wall_2.length"]
    assert str(m.value) == "10.00" and m.verification_status == "unverified"
    assert m.method == "photo_reference_taps" and m.source == "api:photo-reference"
    assert m.confidence == "medium"
    assert _store(app).db.query(JobPhoto).count() == 1


def test_phone_photo_measurement_refuses_bad_taps_and_saves_nothing(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    html = admin_client.post("/jobs/basement-chen/measure/phone-link",
                             data={"_csrf": CSRF}).get_data(as_text=True)
    token = re.search(r"/phone/([0-9a-f]{32}\.[A-Za-z0-9_\-]+)", html).group(1)
    phone = app.test_client()
    with phone.session_transaction() as s:
        s["_csrf"] = CSRF
    points = {"corners": [[100, 100], [100, 400], [400, 100], [400, 400]], "ends": [[0, 0], [50, 50]],
              "image_w": 1600, "image_h": 1200, "reference": "plywood"}
    r = phone.post(f"/phone/{token}/photo-measure", headers={"Accept": "application/json"}, data={
        "_csrf": CSRF, "kind": "wall", "number": "2", "part": "length",
        "points": json.dumps(points), "photo": (io.BytesIO(JPEG), "p.jpg")})
    assert r.status_code == 400 and "in order" in r.get_json()["error"]
    assert _store(app).db.query(JobPhoto).count() == 0
    assert "wall_2.length" not in {x.key for x in _store(app).get("basement-chen").measurements}
