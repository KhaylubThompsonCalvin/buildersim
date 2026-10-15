"""Marker-based photo measurement (2026-10-14; research run manors-20261014-9b831d, recommendation R1).

REQ-K1 A printed ChArUco board in a photo is found automatically; its interpolated chessboard corners
       (known positions in millimetres) give the photo-to-plane mapping by least squares.
REQ-K2 Two tapped ends on the board's plane give a length; on a synthetic photo with known geometry the
       length is recovered within 1 percent.
REQ-K3 No board: detection says so (the phone falls back to guided reference taps).
REQ-K4 Confidence never exceeds "medium", and is "low" when the ends are far from the board or the fit is poor.
REQ-K5 An overlay image shows the detected corners, the board outline, and the measured line.
REQ-K6 A printable board is generated at true size for a stated print resolution.
These tests use rendered images only. They do NOT establish real-world accuracy: that needs the physical
test against a tape measure (docs/owner/photo-measure-physical-test.md).
"""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from webapp.services import marker_measure as mm

#: A projective camera that maps the board plane (millimetres) to a 2400 x 1800 photo: tilted and angled.
H_TRUE = np.array([[3.2, 0.42, 520.0], [0.09, 3.05, 260.0], [0.00022, 0.00031, 1.0]])


def _to_image(x_mm, y_mm):
    p = H_TRUE @ np.array([x_mm, y_mm, 1.0])
    return (float(p[0] / p[2]), float(p[1] / p[2]))


def _synthetic_photo(with_board=True, width=2400, height=1800):
    """Render the board (true size, 10 px per mm) and warp it into a grey 'wall' photo with H_TRUE."""
    canvas = np.full((height, width), 170, np.uint8)
    if with_board:
        art = mm.board_image(px_per_mm=10)             # board drawing; (0,0) is the board's top-left in mm*10
        scale = np.diag([0.1, 0.1, 1.0])                # art pixels -> millimetres
        warped = cv2.warpPerspective(art, H_TRUE @ scale, (width, height), borderValue=170)
        canvas = warped
    ok, buf = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return buf.tobytes()


def test_board_is_found_with_many_corners():
    det = mm.detect(_synthetic_photo(), square_mm=mm.SQUARE_MM)
    assert det is not None
    assert det.corners_found >= 12 and det.rms_mm < 1.0
    assert det.image_w == 2400 and det.image_h == 1800


def test_a_known_length_on_the_plane_is_recovered_within_one_percent():
    det = mm.detect(_synthetic_photo(), square_mm=mm.SQUARE_MM)
    a, b = _to_image(-200.0, 400.0), _to_image(700.0, 400.0)      # 900 mm, partly beyond the board
    r = mm.measure(det, a, b)
    assert abs(float(r.mm) - 900.0) / 900.0 < 0.01
    assert float(r.feet) == pytest.approx(900.0 / 304.8, abs=0.02)


def test_no_board_means_no_detection():
    assert mm.detect(_synthetic_photo(with_board=False), square_mm=mm.SQUARE_MM) is None


def test_not_an_image_is_refused():
    with pytest.raises(mm.MarkerMeasureError):
        mm.detect(b"\xff\xd8\xff\xe0 not really a jpeg", square_mm=mm.SQUARE_MM)


def test_confidence_is_medium_near_the_board_and_low_far_away():
    det = mm.detect(_synthetic_photo(), square_mm=mm.SQUARE_MM)
    near = mm.measure(det, _to_image(0.0, 100.0), _to_image(150.0, 100.0))
    far = mm.measure(det, _to_image(-900.0, 100.0), _to_image(1500.0, 100.0))
    assert near.confidence == "medium" and far.confidence == "low"
    assert "high" not in (near.confidence, far.confidence)


def test_an_implausible_square_size_is_refused():
    with pytest.raises(mm.MarkerMeasureError):
        mm.detect(_synthetic_photo(), square_mm=2.0)


def test_overlay_is_a_jpeg_showing_the_measurement():
    photo = _synthetic_photo()
    det = mm.detect(photo, square_mm=mm.SQUARE_MM)
    a, b = _to_image(0.0, 100.0), _to_image(150.0, 100.0)
    r = mm.measure(det, a, b)
    out = mm.overlay(photo, det, a, b, label=r.label)
    assert out.startswith(b"\xff\xd8\xff") and out != photo
    img = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR)
    assert img is not None and max(img.shape[:2]) <= 1600


def test_printable_board_is_true_size_at_300_dpi():
    png = mm.printable_board_png(dpi=300)
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    assert img.shape[1] == round(8.5 * 300) and img.shape[0] == round(11 * 300)     # US letter page
    board_w_mm = mm.SQUARES_X * mm.SQUARE_MM
    assert board_w_mm == 150.0


# --- 2026-10-14 audit (run manors-20261014-788749): measured board size, quality gates -------------
# REQ-K7 The measured printed board width and height set the scale (x and y separately), so ordinary
#        printer enlargement does not change the algorithm. An unmeasured board is labelled and low.
# REQ-K8 Corners that do not span the board are refused; an outlying corner is dropped by a robust fit.
# REQ-K9 Squares small in the photo (under 40 px) cap confidence at low.

def _printed_photo(sx, sy, h=None, size=(2400, 1800)):
    """The board printed sx, sy times too large, photographed through H_TRUE (real wall millimetres)."""
    art = mm.board_image(px_per_mm=10)
    m = (H_TRUE if h is None else h) @ np.diag([sx * 0.1, sy * 0.1, 1.0])
    img = cv2.warpPerspective(art, m, size, borderValue=170)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()


def test_a_measured_board_size_corrects_an_enlarged_print():
    photo = _printed_photo(1.06, 1.06)
    wrong = mm.measure(mm.detect(photo, square_mm=mm.SQUARE_MM), _to_image(-200, 400), _to_image(700, 400))
    assert abs(float(wrong.mm) - 900) / 900 > 0.04          # the error the owner's printer would cause
    det = mm.detect(photo, board_w_mm=159.0, board_h_mm=222.6)
    r = mm.measure(det, _to_image(-200, 400), _to_image(700, 400))
    assert abs(float(r.mm) - 900) / 900 < 0.01 and det.scale_source == "measured"


def test_width_and_height_scale_separately():
    det = mm.detect(_printed_photo(1.06, 1.02), board_w_mm=159.0, board_h_mm=214.2)
    across = mm.measure(det, _to_image(-200, 400), _to_image(700, 400))
    down = mm.measure(det, _to_image(60, -150), _to_image(60, 450))
    assert abs(float(across.mm) - 900) / 900 < 0.01 and abs(float(down.mm) - 600) / 600 < 0.01


def test_an_unmeasured_board_is_labelled_and_low_confidence():
    det = mm.detect(_synthetic_photo())
    r = mm.measure(det, _to_image(0.0, 100.0), _to_image(150.0, 100.0))
    assert det.scale_source == "assumed" and r.confidence == "low" and "not measured" in r.explain


def test_implausible_or_mismatched_board_sizes_are_refused():
    for w, h in ((100.0, 210.0), (150.0, 300.0), (159.0, 200.0)):
        with pytest.raises(mm.MarkerMeasureError):
            mm.detect(_synthetic_photo(), board_w_mm=w, board_h_mm=h)


def test_corners_in_one_row_do_not_span_the_board():
    assert not mm.spans_board(np.array([0, 1, 2, 3]))                  # inner corners of the first row
    assert not mm.spans_board(np.array([0, 4, 8, 12, 16, 20]))          # one column
    assert mm.spans_board(np.arange(24))


def test_an_outlying_corner_is_dropped_by_the_robust_fit():
    obj = np.array([[x * 30.0, y * 30.0] for y in range(1, 7) for x in range(1, 5)])
    img = np.array([_to_image(x, y) for x, y in obj])
    img[5] += (25.0, -18.0)                                             # one corner far out of place
    h, rms, inliers = mm.fit_plane(img, obj)
    assert inliers == len(obj) - 1 and rms < 0.2


def test_small_squares_in_the_photo_cap_confidence():
    small = np.array([[1.2, 0.15, 900.0], [0.03, 1.14, 700.0], [0.000075, 0.00012, 1.0]])
    det = mm.detect(_printed_photo(1.0, 1.0, h=small), square_mm=mm.SQUARE_MM)
    assert det is not None and det.square_px < 40

    def img(x, y):
        v = small @ np.array([x, y, 1.0])
        return (v[0] / v[2], v[1] / v[2])
    r = mm.measure(det, img(0.0, 100.0), img(150.0, 100.0))
    assert r.confidence == "low" and "small in the photo" in r.explain
