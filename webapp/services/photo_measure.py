"""Measure from one photo with a known-size reference (2026-10-12).

The proven method for single-photo measurement on a flat surface is planar
perspective correction (a homography): four image points whose real
positions are known (the corners of a rectangle of known size lying flat on
the same surface) fix the mapping from the photo to that surface, so any two
points on the surface can be measured. This is the standard four-point
direct linear transform from photogrammetry and computer vision (the same
mapping OpenCV computes with getPerspectiveTransform), implemented here in
plain Python so the server recomputes every result itself.

What it cannot do, and says so: points off the reference's surface (a wall
behind a sheet held at an angle) are wrong, and accuracy falls the farther
the measured points are from the reference. So:
- the result is a Camera estimate (method rgb_metric_depth), unverified until
  the contractor confirms it
- confidence is "medium" only when both ends stay within about one reference
  size of the reference and the reference is not tiny; otherwise "low"
For depth-sensing scans the native apps use Apple RoomPlan (LiDAR) and
Google ARCore, the phone platforms' own measurement frameworks.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

#: Reference objects: (label, width in, height in). Width is the left-to-right
#: edge between the first two tapped corners.
REFERENCES: dict[str, tuple[str, float, float]] = {
    "plywood": ("4 x 8 ft sheet (plywood, drywall, OSB)", 48.0, 96.0),
    "door36": ("Door slab 36 x 80 in", 36.0, 80.0),
    "door32": ("Door slab 32 x 80 in", 32.0, 80.0),
    "door30": ("Door slab 30 x 80 in", 30.0, 80.0),
    "letter": ("Letter paper 8.5 x 11 in", 8.5, 11.0),
}
MIN_REF_IN, MAX_REF_IN = 6.0, 240.0
MIN_SIDE_PX = 12.0
SMALL_REFERENCE_IN = 24.0       # a reference smaller than this caps confidence at low
MEDIUM_REACH = 1.0              # ends within 1 reference size of the reference


class PhotoMeasureError(Exception):
    pass


@dataclass(frozen=True)
class Result:
    feet: Decimal
    confidence: str
    reach: float                  # how far beyond the reference, in reference sizes
    reference: str
    explain: str


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (8 x 8)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            raise PhotoMeasureError("Those four corners do not form a usable rectangle. Tap them again.")
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def homography(src: list[tuple[float, float]], dst: list[tuple[float, float]]) -> list[float]:
    """3x3 matrix (row-major, h33 = 1) mapping src points to dst points."""
    a, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return _solve(a, b) + [1.0]


def apply(h: list[float], p: tuple[float, float]) -> tuple[float, float]:
    x, y = p
    w = h[6] * x + h[7] * y + h[8]
    if abs(w) < 1e-9:
        raise PhotoMeasureError("A point is too close to the horizon of the photo to measure.")
    return ((h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w), w


def _convex_in_order(q: list[tuple[float, float]]) -> bool:
    signs = []
    for i in range(4):
        (x1, y1), (x2, y2), (x3, y3) = q[i], q[(i + 1) % 4], q[(i + 2) % 4]
        signs.append((x2 - x1) * (y3 - y2) - (y2 - y1) * (x3 - x2))
    return all(s > 0 for s in signs) or all(s < 0 for s in signs)


def _points(raw, count: int, width: float, height: float, what: str) -> list[tuple[float, float]]:
    try:
        pts = [(float(x), float(y)) for x, y in raw]
    except (TypeError, ValueError):
        raise PhotoMeasureError(f"The {what} points are not readable. Tap them again.") from None
    if len(pts) != count:
        raise PhotoMeasureError(f"Tap exactly {count} {what} points.")
    for x, y in pts:
        if not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= width and 0 <= y <= height):
            raise PhotoMeasureError(f"A {what} point is outside the photo.")
    return pts


def reference_size(key: str, custom_w=None, custom_h=None) -> tuple[str, float, float]:
    if key in REFERENCES:
        return REFERENCES[key]
    if key != "custom":
        raise PhotoMeasureError("Choose what the reference is.")
    try:
        w, h = float(custom_w), float(custom_h)
    except (TypeError, ValueError):
        raise PhotoMeasureError("Enter the reference's width and height in inches.") from None
    if not (MIN_REF_IN <= w <= MAX_REF_IN and MIN_REF_IN <= h <= MAX_REF_IN):
        raise PhotoMeasureError(f"The reference must be {MIN_REF_IN:g} to {MAX_REF_IN:g} inches on each side.")
    return (f"Your reference {w:g} x {h:g} in", w, h)


def measure(*, corners, ends, image_w, image_h, reference: str,
            custom_w=None, custom_h=None) -> Result:
    """corners: the reference's top-left, top-right, bottom-right, bottom-left
    (image pixels); ends: the two ends of what is measured (image pixels)."""
    try:
        iw, ih = float(image_w), float(image_h)
    except (TypeError, ValueError):
        raise PhotoMeasureError("The photo size is missing. Take the photo again.") from None
    if not (50 <= iw <= 10000 and 50 <= ih <= 10000):
        raise PhotoMeasureError("The photo size is not usable. Take the photo again.")
    name, rw, rh = reference_size(reference, custom_w, custom_h)
    quad = _points(corners, 4, iw, ih, "corner")
    tips = _points(ends, 2, iw, ih, "end")
    if not _convex_in_order(quad):
        raise PhotoMeasureError("Tap the corners in order around the reference: top-left, top-right, bottom-right, bottom-left.")
    for i in range(4):
        if math.dist(quad[i], quad[(i + 1) % 4]) < MIN_SIDE_PX:
            raise PhotoMeasureError("The reference is too small in the photo. Move closer or use a bigger reference.")
    if math.dist(*tips) < MIN_SIDE_PX:
        raise PhotoMeasureError("The two ends are too close together to measure.")

    h = homography(quad, [(0.0, 0.0), (rw, 0.0), (rw, rh), (0.0, rh)])
    signs = [apply(h, p)[1] > 0 for p in quad + tips]
    if len(set(signs)) != 1:
        raise PhotoMeasureError("An end is beyond the horizon of the reference's surface. It must be on the same flat surface.")
    (ax, ay), _ = apply(h, tips[0])
    (bx, by), _ = apply(h, tips[1])
    inches = math.hypot(bx - ax, by - ay)
    if not (0 < inches < 12 * 1000):
        raise PhotoMeasureError("That size is not plausible. Check the taps.")

    size = max(rw, rh)

    def outside(px, py):          # distance outside the reference rectangle, in reference sizes
        dx = max(0.0, -px, px - rw)
        dy = max(0.0, -py, py - rh)
        return math.hypot(dx, dy) / size

    reach = max(outside(ax, ay), outside(bx, by))
    confidence = "medium" if (reach <= MEDIUM_REACH and size >= SMALL_REFERENCE_IN) else "low"
    feet = (Decimal(str(inches)) / Decimal(12)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    why = ("ends within one reference size" if reach <= MEDIUM_REACH
           else f"ends reach {reach:.1f} reference sizes away")
    if size < SMALL_REFERENCE_IN:
        why += "; small reference"
    explain = (f"{feet} ft from a photo, using {name} as the reference; {why}; "
               f"{confidence} confidence. Only right if both ends are on the reference's flat surface.")
    return Result(feet=feet, confidence=confidence, reach=reach, reference=name, explain=explain)
