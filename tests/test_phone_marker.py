"""Marker measurement through the phone link, end to end (2026-10-14).

REQ-P1 The phone can ask whether a board is in its photo (nothing is saved by asking).
REQ-P2 A marker measurement lands UNVERIFIED with method photo_marker_plane, its photo, an overlay photo,
       and provenance (board, corners found, fit residual); the server re-detects and never trusts the
       phone's numbers.
REQ-P3 The guided fallback (four tapped reference corners) is labelled photo_reference_taps.
REQ-P4 An unverified photo size never feeds the estimate until the office confirms it.
"""
from __future__ import annotations

import io
import json

from tests.conftest import CSRF
from tests.test_marker_measure import _synthetic_photo, _to_image
from tests.test_phone_link import _link, _phone, _store
from tests.test_photo_measure import JPEG, _plywood_corners, _project
from webapp.models import CaptureSession, JobPhoto
from webapp.services import marker_measure as mm


def test_detect_endpoint_reports_the_board_and_saves_nothing(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    r = _phone(app).post(f"/phone/{token}/marker-detect", headers={"Accept": "application/json"},
                         data={"_csrf": CSRF, "photo": (io.BytesIO(_synthetic_photo()), "p.jpg")})
    body = r.get_json()
    assert r.status_code == 200 and body["found"] is True and body["corners_found"] >= 12
    assert len(body["outline"]) == 4 and body["image_w"] == 2400
    assert _store(app).db.query(JobPhoto).count() == 0


def test_detect_endpoint_without_a_board_says_to_tap(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    r = _phone(app).post(f"/phone/{token}/marker-detect", headers={"Accept": "application/json"},
                         data={"_csrf": CSRF, "photo": (io.BytesIO(_synthetic_photo(with_board=False)), "p.jpg")})
    assert r.get_json()["found"] is False


def test_marker_measurement_lands_unverified_with_photo_overlay_and_provenance(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    points = {"mode": "marker", "ends": [_to_image(-200.0, 400.0), _to_image(700.0, 400.0)],
              "square_mm": mm.SQUARE_MM}
    r = _phone(app).post(f"/phone/{token}/photo-measure", headers={"Accept": "application/json"}, data={
        "_csrf": CSRF, "kind": "door", "number": "1", "part": "width",
        "points": json.dumps(points), "photo": (io.BytesIO(_synthetic_photo()), "p.jpg")})
    body = r.get_json()
    assert body["ok"] is True, body
    view = _store(app).get("basement-chen")
    m = {x.key: x for x in view.measurements}["door_1.width"]
    assert m.verification_status == "unverified" and not m.usable
    assert m.method == "photo_marker_plane" and m.source == "api:photo-reference"
    assert abs(float(m.value) - 900.0 / 304.8) < 0.04
    assert m.confidence in ("medium", "low")
    photos = _store(app).db.query(JobPhoto).all()
    assert len(photos) == 2 and any((p.caption or "").startswith("Overlay") for p in photos)
    info = _store(app).db.query(CaptureSession).filter_by(provider_id="photo-reference").one().device_info
    assert "ChArUco" in info and "corners 24" in info and "fit " in info and "overlay " in info
    caption = next(p.caption for p in photos if (p.caption or "").startswith("Overlay"))
    assert "24 corners" in caption and "fit" in caption       # shown on the desktop next to the photo


def test_marker_mode_without_a_board_is_refused_and_saves_nothing(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    points = {"mode": "marker", "ends": [[10, 10], [500, 10]], "square_mm": mm.SQUARE_MM}
    r = _phone(app).post(f"/phone/{token}/photo-measure", headers={"Accept": "application/json"}, data={
        "_csrf": CSRF, "kind": "door", "number": "1", "part": "width",
        "points": json.dumps(points), "photo": (io.BytesIO(_synthetic_photo(with_board=False)), "p.jpg")})
    assert r.status_code == 400 and "board" in r.get_json()["error"].lower()
    assert _store(app).db.query(JobPhoto).count() == 0


def test_tapped_reference_fallback_is_labelled_as_taps(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    points = {"corners": _plywood_corners(), "ends": [_project(0, 50), _project(120, 50)],
              "image_w": 1600, "image_h": 1200, "reference": "plywood"}
    r = _phone(app).post(f"/phone/{token}/photo-measure", headers={"Accept": "application/json"}, data={
        "_csrf": CSRF, "kind": "wall", "number": "2", "part": "length",
        "points": json.dumps(points), "photo": (io.BytesIO(JPEG), "p.jpg")})
    assert r.get_json()["ok"] is True
    m = {x.key: x for x in _store(app).get("basement-chen").measurements}["wall_2.length"]
    assert m.method == "photo_reference_taps" and m.verification_status == "unverified"


def test_the_method_has_a_plain_label_for_the_office():
    from webapp.viewmodels import METHOD_LABELS
    assert "printed reference board" in METHOD_LABELS["photo_marker_plane"].lower()
    assert "tapped" in METHOD_LABELS["photo_reference_taps"].lower()


def test_the_office_can_download_the_printable_board(admin_client):
    r = admin_client.get("/jobs/basement-chen/measure/board.png")
    assert r.status_code == 200 and r.mimetype == "image/png" and r.data.startswith(b"\x89PNG")
    page = admin_client.get("/jobs/basement-chen/measure/").get_data(as_text=True)
    assert "/jobs/basement-chen/measure/board.png" in page


def test_the_board_is_not_public(app):
    assert app.test_client().get("/jobs/basement-chen/measure/board.png").status_code in (302, 401, 403)


def test_the_phone_page_offers_the_printed_board(app, admin_client):
    token, _ = _link(admin_client)
    html = _phone(app).get(f"/phone/{token}").get_data(as_text=True)
    assert 'value="board"' in html and "marker-detect" in html and 'id="pm-board-w"' in html


# --- measured board size and larger measurement photos (audit 2026-10-14) ---------------------------

def _big_board_jpeg():
    """A board photo over 1 MB (noisy wall), the size a 3200 px phone photo reaches."""
    import cv2
    import numpy as np
    rng = np.random.default_rng(7)
    base = cv2.imdecode(np.frombuffer(_synthetic_photo(), np.uint8), cv2.IMREAD_GRAYSCALE)
    big = cv2.resize(base, (3200, 2400), interpolation=cv2.INTER_CUBIC).astype(np.int16)
    big = np.clip(big + rng.integers(-12, 13, big.shape), 0, 255).astype(np.uint8)
    data = cv2.imencode(".jpg", big, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()
    assert 1_100_000 < len(data) < 4_000_000, len(data)
    return data


def test_measured_board_size_is_used_and_recorded(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    points = {"mode": "marker", "ends": [_to_image(-200.0, 400.0), _to_image(700.0, 400.0)],
              "board_w_mm": "150.5", "board_h_mm": "210.4"}
    r = _phone(app).post(f"/phone/{token}/photo-measure", headers={"Accept": "application/json"}, data={
        "_csrf": CSRF, "kind": "door", "number": "1", "part": "width",
        "points": json.dumps(points), "photo": (io.BytesIO(_synthetic_photo()), "p.jpg")})
    assert r.get_json()["ok"] is True
    info = _store(app).db.query(CaptureSession).filter_by(provider_id="photo-reference").one().device_info
    assert "board measured 150.5 x 210.4 mm" in info


def test_large_measurement_photos_are_accepted_only_for_measuring(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    big = _big_board_jpeg()
    det = _phone(app).post(f"/phone/{token}/marker-detect", headers={"Accept": "application/json"},
                           data={"_csrf": CSRF, "photo": (io.BytesIO(big), "p.jpg")})
    assert det.status_code == 200 and det.get_json()["found"] is True
    general = _phone(app).post(f"/phone/{token}/photo", headers={"Accept": "application/json"},
                               data={"_csrf": CSRF, "photo": (io.BytesIO(big), "p.jpg")})
    assert general.status_code in (400, 413)


def test_the_phone_page_asks_for_the_measured_board_size(app, admin_client):
    token, _ = _link(admin_client)
    html = _phone(app).get(f"/phone/{token}").get_data(as_text=True)
    assert 'id="pm-board-w"' in html and 'id="pm-board-h"' in html and 'id="pm-square"' not in html
