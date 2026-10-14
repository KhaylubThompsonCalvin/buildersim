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
MIN_CORNERS = 8                  # interpolated chessboard corners needed for a fit
MAX_RMS_FOR_MEDIUM_MM = 1.0      # fit residual on the board above this caps confidence at low
MEDIUM_REACH = 1.0               # ends within one board size of the board
MAX_OVERLAY_SIDE = 1600


class MarkerMeasureError(Exception):
    """Named failure; safe to show on the phone."""


@dataclass(frozen=True)
class Detection:
    square_mm: float
    corners_found: int
    rms_mm: float                       # least-squares fit residual on the board's corners
    image_w: int
    image_h: int
    h: np.ndarray                       # 3x3, photo pixels -> board plane millimetres
    image_corners: np.ndarray           # N x 2 detected corner positions (pixels)
    outline: list[tuple[float, float]]  # the board's four outer corners in the photo

    @property
    def board_w_mm(self) -> float:
        return SQUARES_X * self.square_mm

    @property
    def board_h_mm(self) -> float:
        return SQUARES_Y * self.square_mm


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
    top = round(25 * px_per_mm)
    left = (page_w - art.shape[1]) // 2
    page[top:top + art.shape[0], left:left + art.shape[1]] = art
    y = top + art.shape[0] + round(12 * px_per_mm)
    line = round(100 * px_per_mm)
    cv2.line(page, (left, y), (left + line, y), 0, max(1, round(0.4 * px_per_mm)))
    for x in (left, left + line):
        cv2.line(page, (x, y - round(3 * px_per_mm)), (x, y + round(3 * px_per_mm)), 0,
                 max(1, round(0.4 * px_per_mm)))
    scale = dpi / 300.0
    text = [
        "Manors Bid measuring board. Print at 100% (Actual size), not 'Fit to page'.",
        f"Check: the line above is 100 mm; each square should be {SQUARE_MM:g} mm.",
        "Measure one square with a ruler; if it is not 30 mm, enter what you measured.",
        "Tape the board flat on the surface you measure. Keep the page flat and uncreased.",
    ]
    for i, t in enumerate(text):
        cv2.putText(page, t, (left - round(10 * px_per_mm), y + round((14 + 8 * i) * px_per_mm)),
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


def detect(photo: bytes, square_mm: float = SQUARE_MM) -> Detection | None:
    """Find the board in a photo. None when no usable board is in it."""
    try:
        sq = float(square_mm)
    except (TypeError, ValueError):
        raise MarkerMeasureError("Enter the printed square size in millimetres.") from None
    if not (math.isfinite(sq) and MIN_SQUARE_MM <= sq <= MAX_SQUARE_MM):
        raise MarkerMeasureError(
            f"The printed square must be {MIN_SQUARE_MM:g} to {MAX_SQUARE_MM:g} mm. Measure one square again.")
    gray = _decode(photo)
    board = _board(sq)
    corners, ids, _marker_corners, _marker_ids = cv2.aruco.CharucoDetector(board).detectBoard(gray)
    if corners is None or ids is None or len(ids) < MIN_CORNERS:
        return None
    img_pts = corners.reshape(-1, 2).astype(np.float64)
    obj_all = board.getChessboardCorners().reshape(-1, 3)[:, :2]
    obj_pts = obj_all[ids.reshape(-1)].astype(np.float64)
    h, _mask = cv2.findHomography(img_pts, obj_pts, 0)
    if h is None:
        return None
    mapped = cv2.perspectiveTransform(img_pts.reshape(-1, 1, 2), h).reshape(-1, 2)
    rms = float(np.sqrt(np.mean(np.sum((mapped - obj_pts) ** 2, axis=1))))
    inv = np.linalg.inv(h)
    w_mm, h_mm = SQUARES_X * sq, SQUARES_Y * sq
    outline = [_apply(inv, p)[0] for p in ((0, 0), (w_mm, 0), (w_mm, h_mm), (0, h_mm))]
    return Detection(square_mm=sq, corners_found=int(len(ids)), rms_mm=rms,
                     image_w=int(gray.shape[1]), image_h=int(gray.shape[0]),
                     h=h, image_corners=img_pts, outline=outline)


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
    confidence = "medium" if (reach <= MEDIUM_REACH and good_fit) else "low"
    mm_d = Decimal(str(mm)).quantize(Decimal("0.1"), ROUND_HALF_UP)
    feet = (Decimal(str(mm)) / Decimal("304.8")).quantize(Decimal("0.01"), ROUND_HALF_UP)
    inches = Decimal(str(mm)) / Decimal("25.4")
    label = f"{feet} ft ({inches.quantize(Decimal('0.1'), ROUND_HALF_UP)} in)"
    why = ("ends within one board size of the board" if reach <= MEDIUM_REACH
           else f"ends reach {reach:.1f} board sizes away")
    if not good_fit:
        why += f"; the board fit is loose ({det.rms_mm:.2f} mm)"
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
