"""Measure from one photo with a printed ChArUco board (2026-10-14).

Research run manors-20261014-9b831d, recommendation R1. OpenCV's documentation
says ArUco marker corners are not very accurate even after refinement, while a
ChArUco board interpolates chessboard corners that are accurate at subpixel
level, and recommends ChArUco when high precision is needed. A perspective
mapping between the photo and a flat surface needs at least four points; the
board gives up to 24, so the mapping is fitted by least squares and its fit
residual is reported.

What it cannot do, and says so:
- points off the board's flat surface are wrong (one photo sees one plane);
- accuracy falls the farther the measured ends are from the board, and lens
  distortion grows toward the photo's edges (no camera calibration here);
- so a result is never "high" confidence and is always saved unverified until
  a person confirms it.
Synthetic tests prove the geometry. Real accuracy is unknown until the physical
test against a tape measure (docs/owner/photo-measure-physical-test.md).

Audit 2026-10-14 (research run manors-20261014-788749):
- Board size. OpenCV notes that boards printed on office printers are often
  not accurate and that the board should be measured precisely. A one-photo
  fit cannot see a uniform print-scale error, so the measured printed width
  and height set the scale (x and y separately); an unmeasured board is
  labelled and capped at low confidence.
- Quality gates. Corners must span at least two rows and two columns; the fit
  is robust (RANSAC, then least squares on the inliers); squares under 40 px
  in the photo cap confidence at low.

OpenCV (opencv-python-headless) is Apache 2 licensed and runs locally.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import cv2
import numpy as np

#: The printed board: 5 x 7 squares of 30 mm (150 x 210 mm, fits US letter and A4).
SQUARES_X, SQUARES_Y = 5, 7
SQUARE_MM = 30.0
MARKER_RATIO = 22.0 / 30.0
DICTIONARY = cv2.aruco.DICT_5X5_100
BOARD_NAME = "ChArUco 5x7, DICT_5X5_100"

MIN_SQUARE_MM, MAX_SQUARE_MM = 10.0, 200.0
BOARD_SIZE_TOLERANCE = 0.15      # a measured board may differ from nominal by up to 15 percent
MAX_SCALE_MISMATCH = 0.05        # width and height scales may differ by up to 5 percent
MIN_CORNERS = 8                  # interpolated chessboard corners needed for a fit
RANSAC_MM = 2.0                  # a corner further than this from the fitted plane is an outlier
MIN_SQUARE_PX_FOR_MEDIUM = 40.0  # smaller squares in the photo cap confidence at low
MAX_RMS_FOR_MEDIUM_MM = 1.0      # fit residual on the board above this caps confidence at low
MEDIUM_REACH = 1.0               # ends within one board size of the board
MAX_OVERLAY_SIDE = 1600


class MarkerMeasureError(Exception):
    """Named failure; safe to show on the phone."""


@dataclass(frozen=True)
class Detection:
    square_mm: float                    # square width (x); equals square_y_mm unless measured otherwise
    corners_found: int
    rms_mm: float                       # fit residual on the inlier corners
    image_w: int
    image_h: int
    h: np.ndarray                       # 3x3, photo pixels -> board plane millimetres
    image_corners: np.ndarray           # N x 2 detected corner positions (pixels)
    outline: list[tuple[float, float]]  # the board's four outer corners in the photo
    square_y_mm: float = 0.0
    scale_source: str = "assumed"       # "measured" (entered by a person) or "assumed" (nominal size)
    square_px: float = 0.0              # typical square side in the photo, pixels
    inliers: int = 0

    @property
    def board_w_mm(self) -> float:
        return SQUARES_X * self.square_mm

    @property
    def board_h_mm(self) -> float:
        return SQUARES_Y * (self.square_y_mm or self.square_mm)


@dataclass(frozen=True)
class Measure:
    mm: Decimal
    feet: Decimal
    confidence: str
    reach: float                # how far beyond the board, in board sizes
    label: str
    explain: str


def _board(square_mm: float):
    dictionary = cv2.aruco.getPredefinedDictionary(DICTIONARY)
    return cv2.aruco.CharucoBoard((SQUARES_X, SQUARES_Y), square_mm,
                                  square_mm * MARKER_RATIO, dictionary)


def board_image(px_per_mm: float = 10.0) -> np.ndarray:
    """The board drawn at true proportions with no margin: pixel (u, v) is (u / px_per_mm,
    v / px_per_mm) millimetres from the board's top-left corner."""
    w = int(round(SQUARES_X * SQUARE_MM * px_per_mm))
    h = int(round(SQUARES_Y * SQUARE_MM * px_per_mm))
    return _board(SQUARE_MM).generateImage((w, h), marginSize=0, borderBits=1)


def printable_board_png(dpi: int = 300) -> bytes:
    """A US letter page with the board at true size for printing at 100 percent (Actual size),
    a 100 mm check line, and the instructions."""
    if not 150 <= dpi <= 1200:
        raise MarkerMeasureError("Choose a print resolution from 150 to 1200 dpi.")
    page_w, page_h = round(8.5 * dpi), round(11 * dpi)
    page = np.full((page_h, page_w), 255, np.uint8)
    px_per_mm = dpi / 25.4
    art = board_image(px_per_mm)
    top = round(15 * px_per_mm)
    left = (page_w - art.shape[1]) // 2
    page[top:top + art.shape[0], left:left + art.shape[1]] = art
    y = top + art.shape[0] + round(8 * px_per_mm)
    line = round(100 * px_per_mm)
    cv2.line(page, (left, y), (left + line, y), 0, max(1, round(0.4 * px_per_mm)))
    for x in (left, left + line):
        cv2.line(page, (x, y - round(3 * px_per_mm)), (x, y + round(3 * px_per_mm)), 0,
                 max(1, round(0.4 * px_per_mm)))
    scale = dpi / 300.0
    text = [
        "Manors Bid measuring board. Print at 100% (Actual size), not 'Fit to page'.",
        "The line above is about 100 mm; the board about 150 x 210 mm. Printers vary.",
        "With a ruler, measure the board's width and height (outer edges of the squares)",
        "and enter both on the phone page. Measured sizes set the scale.",
        "Tape the board flat on the surface you measure. Keep the page flat and uncreased.",
    ]
    for i, t in enumerate(text):
        cv2.putText(page, t, (left - round(10 * px_per_mm), y + round((10 + 6 * i) * px_per_mm)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1 * scale, 0, max(1, round(2 * scale)), cv2.LINE_AA)
    ok, buf = cv2.imencode(".png", page)
    if not ok:
        raise MarkerMeasureError("The board could not be drawn.")
    return buf.tobytes()


def _decode(photo: bytes, flags=cv2.IMREAD_GRAYSCALE) -> np.ndarray:
    img = None
    if photo:
        img = cv2.imdecode(np.frombuffer(photo, np.uint8), flags)
    if img is None:
        raise MarkerMeasureError("The photo could not be read. Take it again.")
    return img


def _apply(h: np.ndarray, p) -> tuple[tuple[float, float], float]:
    v = h @ np.array([float(p[0]), float(p[1]), 1.0])
    return (float(v[0] / v[2]), float(v[1] / v[2])), float(v[2])


def _number(v, what: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise MarkerMeasureError(f"Enter the {what} in millimetres.") from None
    if not math.isfinite(x):
        raise MarkerMeasureError(f"Enter the {what} in millimetres.")
    return x


def board_scale(square_mm=None, board_w_mm=None, board_h_mm=None) -> tuple[float, float, str]:
    """(square width mm, square height mm, 'measured' or 'assumed') from what a person entered."""
    if board_w_mm not in (None, "") or board_h_mm not in (None, ""):
        w = _number(board_w_mm, "printed board width")
        h = _number(board_h_mm, "printed board height")
        nw, nh = SQUARES_X * SQUARE_MM, SQUARES_Y * SQUARE_MM
        lo, hi = 1 - BOARD_SIZE_TOLERANCE, 1 + BOARD_SIZE_TOLERANCE
        if not (lo * nw <= w <= hi * nw and lo * nh <= h <= hi * nh):
            raise MarkerMeasureError(
                f"The printed board should measure about {nw:g} x {nh:g} mm (outer edges of the squares). "
                "Measure it again, or reprint at Actual size.")
        sx, sy = w / nw, h / nh
        if abs(sx / sy - 1) > MAX_SCALE_MISMATCH:
            raise MarkerMeasureError(
                "The width and height you measured do not match one print scale. Measure both again.")
        return w / SQUARES_X, h / SQUARES_Y, "measured"
    if square_mm not in (None, ""):
        sq = _number(square_mm, "printed square size")
        if not MIN_SQUARE_MM <= sq <= MAX_SQUARE_MM:
            raise MarkerMeasureError(
                f"The printed square must be {MIN_SQUARE_MM:g} to {MAX_SQUARE_MM:g} mm. Measure one square again.")
        return sq, sq, "measured"
    return SQUARE_MM, SQUARE_MM, "assumed"


def spans_board(ids) -> bool:
    """True when the detected inner corners cover at least two rows and two columns of the board."""
    ids = np.asarray(ids).reshape(-1)
    per_row = SQUARES_X - 1
    return len(set((ids // per_row).tolist())) >= 2 and len(set((ids % per_row).tolist())) >= 2


def fit_plane(img_pts, obj_pts):
    """Robust photo-to-plane fit: RANSAC finds outlying corners, then least squares on the inliers.
    Returns (h, rms_mm over the inliers, inlier count) or None."""
    img_pts = np.asarray(img_pts, np.float64).reshape(-1, 2)
    obj_pts = np.asarray(obj_pts, np.float64).reshape(-1, 2)
    if len(img_pts) < 4:
        return None
    _h0, mask = cv2.findHomography(img_pts, obj_pts, cv2.RANSAC, RANSAC_MM)
    if mask is None:
        return None
    keep = mask.reshape(-1).astype(bool)
    if keep.sum() < 4:
        return None
    h, _ = cv2.findHomography(img_pts[keep], obj_pts[keep], 0)
    if h is None:
        return None
    mapped = cv2.perspectiveTransform(img_pts[keep].reshape(-1, 1, 2), h).reshape(-1, 2)
    rms = float(np.sqrt(np.mean(np.sum((mapped - obj_pts[keep]) ** 2, axis=1))))
    return h, rms, int(keep.sum())


def _square_px(ids, img_pts) -> float:
    """Median photo distance between neighbouring inner corners: one square side, in pixels."""
    per_row = SQUARES_X - 1
    where = {int(i): p for i, p in zip(np.asarray(ids).reshape(-1), img_pts)}
    gaps = []
    for i, p in where.items():
        if i % per_row < per_row - 1 and i + 1 in where:
            gaps.append(float(np.linalg.norm(where[i + 1] - p)))
        if i + per_row in where:
            gaps.append(float(np.linalg.norm(where[i + per_row] - p)))
    return float(np.median(gaps)) if gaps else 0.0


def detect(photo: bytes, square_mm=None, board_w_mm=None, board_h_mm=None) -> Detection | None:
    """Find the board in a photo; None when no board is in it. The scale comes from the measured printed
    board (width and height, or one square); without a measurement the nominal size is assumed."""
    sq_x, sq_y, source = board_scale(square_mm, board_w_mm, board_h_mm)
    gray = _decode(photo)
    board = _board(SQUARE_MM)
    corners, ids, _marker_corners, _marker_ids = cv2.aruco.CharucoDetector(board).detectBoard(gray)
    if corners is None or ids is None or len(ids) < MIN_CORNERS:
        return None
    if not spans_board(ids):
        raise MarkerMeasureError(
            "Only a strip of the board is visible. Retake the photo with the whole board in view.")
    img_pts = corners.reshape(-1, 2).astype(np.float64)
    nominal = board.getChessboardCorners().reshape(-1, 3)[:, :2][ids.reshape(-1)].astype(np.float64)
    obj_pts = nominal * np.array([sq_x / SQUARE_MM, sq_y / SQUARE_MM])
    fit = fit_plane(img_pts, obj_pts)
    if fit is None or fit[2] < MIN_CORNERS:
        raise MarkerMeasureError(
            "The board was found but its corners do not fit a flat sheet. Flatten the page and retake the photo.")
    h, rms, inliers = fit
    inv = np.linalg.inv(h)
    w_mm, h_mm = SQUARES_X * sq_x, SQUARES_Y * sq_y
    outline = [_apply(inv, p)[0] for p in ((0, 0), (w_mm, 0), (w_mm, h_mm), (0, h_mm))]
    return Detection(square_mm=sq_x, square_y_mm=sq_y, corners_found=int(len(ids)), rms_mm=rms,
                     image_w=int(gray.shape[1]), image_h=int(gray.shape[0]),
                     h=h, image_corners=img_pts, outline=outline, scale_source=source,
                     square_px=_square_px(ids, img_pts), inliers=inliers)


def measure(det: Detection, a, b) -> Measure:
    """The distance between two photo points that lie on the board's flat surface."""
    try:
        pts = [(float(a[0]), float(a[1])), (float(b[0]), float(b[1]))]
    except (TypeError, ValueError, IndexError):
        raise MarkerMeasureError("The two ends are not readable. Tap them again.") from None
    if not all(math.isfinite(v) for p in pts for v in p):
        raise MarkerMeasureError("The two ends are not readable. Tap them again.")
    if math.dist(*pts) < 12:
        raise MarkerMeasureError("The two ends are too close together to measure.")
    (ax, ay), wa = _apply(det.h, pts[0])
    (bx, by), wb = _apply(det.h, pts[1])
    ref_sign = _apply(det.h, det.image_corners[0])[1] > 0
    if (wa > 0) != ref_sign or (wb > 0) != ref_sign:
        raise MarkerMeasureError("An end is beyond the horizon of the board's surface. It must be on the same flat surface.")
    mm = math.hypot(bx - ax, by - ay)
    if not (0 < mm < 100_000):
        raise MarkerMeasureError("That size is not plausible. Check the taps.")
    size = max(det.board_w_mm, det.board_h_mm)

    def outside(px, py):
        dx = max(0.0, -px, px - det.board_w_mm)
        dy = max(0.0, -py, py - det.board_h_mm)
        return math.hypot(dx, dy) / size

    reach = max(outside(ax, ay), outside(bx, by))
    good_fit = det.rms_mm <= MAX_RMS_FOR_MEDIUM_MM
    measured = det.scale_source == "measured"
    big_enough = det.square_px >= MIN_SQUARE_PX_FOR_MEDIUM
    confidence = "medium" if (reach <= MEDIUM_REACH and good_fit and measured and big_enough) else "low"
    mm_d = Decimal(str(mm)).quantize(Decimal("0.1"), ROUND_HALF_UP)
    feet = (Decimal(str(mm)) / Decimal("304.8")).quantize(Decimal("0.01"), ROUND_HALF_UP)
    inches = Decimal(str(mm)) / Decimal("25.4")
    label = f"{feet} ft ({inches.quantize(Decimal('0.1'), ROUND_HALF_UP)} in)"
    why = ("ends within one board size of the board" if reach <= MEDIUM_REACH
           else f"ends reach {reach:.1f} board sizes away")
    if not good_fit:
        why += f"; the board fit is loose ({det.rms_mm:.2f} mm)"
    if not measured:
        why += "; the printed board size was not measured (nominal size assumed)"
    if not big_enough:
        why += f"; the board's squares are small in the photo ({det.square_px:.0f} px)"
    explain = (f"{label} from a photo of the printed board ({det.corners_found} corners found, "
               f"fit {det.rms_mm:.2f} mm); {why}; {confidence} confidence. "
               "Only right if both ends are on the board's flat surface. Waiting for the office to confirm.")
    return Measure(mm=mm_d, feet=feet, confidence=confidence, reach=reach, label=label, explain=explain)


def overlay(photo: bytes, det: Detection | None, a, b, *, label: str,
            corners=None) -> bytes:
    """The photo with what was used drawn on it: detected board corners and outline (marker mode)
    or the tapped reference corners (tap mode), and the measured line with its label."""
    img = _decode(photo, cv2.IMREAD_COLOR)
    s = max(1.0, max(img.shape[:2]) / 1000.0)
    thick = max(1, round(2 * s))
    if det is not None:
        for x, y in det.image_corners:
            cv2.circle(img, (round(x), round(y)), max(2, round(4 * s)), (0, 200, 0), thick, cv2.LINE_AA)
        poly = np.array([[round(x), round(y)] for x, y in det.outline], np.int32)
        cv2.polylines(img, [poly], True, (0, 200, 0), thick, cv2.LINE_AA)
    if corners:
        poly = np.array([[round(float(x)), round(float(y))] for x, y in corners], np.int32)
        cv2.polylines(img, [poly], True, (255, 160, 0), thick, cv2.LINE_AA)
        for x, y in poly:
            cv2.circle(img, (int(x), int(y)), max(3, round(6 * s)), (255, 160, 0), thick, cv2.LINE_AA)
    pa = (round(float(a[0])), round(float(a[1])))
    pb = (round(float(b[0])), round(float(b[1])))
    cv2.line(img, pa, pb, (0, 0, 255), thick + 1, cv2.LINE_AA)
    for p in (pa, pb):
        cv2.circle(img, p, max(4, round(8 * s)), (0, 0, 255), thick, cv2.LINE_AA)
    text_at = (min(pa[0], pb[0]), max(20, min(pa[1], pb[1]) - round(12 * s)))
    cv2.putText(img, label, text_at, cv2.FONT_HERSHEY_SIMPLEX, 0.8 * s, (0, 0, 0), thick + 3, cv2.LINE_AA)
    cv2.putText(img, label, text_at, cv2.FONT_HERSHEY_SIMPLEX, 0.8 * s, (255, 255, 255), thick, cv2.LINE_AA)
    side = max(img.shape[:2])
    if side > MAX_OVERLAY_SIDE:
        f = MAX_OVERLAY_SIDE / side
        img = cv2.resize(img, (round(img.shape[1] * f), round(img.shape[0] * f)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        raise MarkerMeasureError("The overlay could not be drawn.")
    return buf.tobytes()
