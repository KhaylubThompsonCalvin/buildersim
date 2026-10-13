"""From measurements to work: the camera-to-estimate bridge (2026-10-12).

Every capture path (hand entry, import, simulated scan, the iOS RoomPlan and
Android ARCore apps through the device API) ends as measurements on the job.
This module reads only CONFIRMED (usable) measurements and proposes work items
from them, the way a takeoff turns a scanned room into catalog lines: one
measurement can feed several kinds of work.

Rules, all deterministic and shown to the contractor:
- a wall (``<x>.length`` and ``<x>.height`` in feet): interior wall framing,
  drywall, and wall paint; area = length x height (openings are NOT
  subtracted; that is said on screen)
- a door (``<x>.width`` and ``<x>.height`` with "door" in the key): an
  opening header sized to the door's width
- a room (``room.width`` and ``room.depth``): ceiling paint; area = width x depth
Nothing here prices anything: chosen suggestions go through the store's normal
add-and-reprice path, with every input's source recorded. Unconfirmed values
never become work; units other than feet are not converted.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Suggestion:
    id: str                      # stable, rebuilt server side on submit
    group: str                   # "Wall 1", "Door 1", "Room"
    assembly_id: str
    name: str
    inputs: dict
    sources: dict
    explain: str                 # the arithmetic, in plain words


@dataclass
class Group:
    title: str
    suggestions: list = field(default_factory=list)
    waiting: list = field(default_factory=list)   # labels still unconfirmed


def _fmt(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _group_title(m) -> str:
    label = m.label or m.key
    return label.split(" - ")[0].strip() if " - " in label else m.key.rsplit(".", 1)[0]


def build(view, store) -> list[Group]:
    by_key = {m.key: m for m in view.measurements}
    prefixes: dict[str, set[str]] = {}
    for key in by_key:
        if "." in key:
            prefix, part = key.rsplit(".", 1)
            prefixes.setdefault(prefix, set()).add(part)
    groups: list[Group] = []
    have = {a.id for group in store.assemblies_by_trade().values() for a in group}

    def usable(key):
        m = by_key.get(key)
        return m if (m is not None and m.usable and m.unit == "ft") else None

    for prefix in sorted(prefixes):
        parts = prefixes[prefix]
        is_door = "door" in prefix.lower()
        if not is_door and {"length", "height"} <= parts:
            first = by_key[f"{prefix}.length"]
            g = Group(_group_title(first))
            length, height = usable(f"{prefix}.length"), usable(f"{prefix}.height")
            if length is None or height is None:
                g.waiting = [by_key[f"{prefix}.{p}"].label for p in ("length", "height")
                             if usable(f"{prefix}.{p}") is None]
                groups.append(g)
                continue
            area = length.value * height.value
            src_l = {"measurement": length.key}
            src_h = {"measurement": height.key}
            derived = {"derived": {"from": [length.key, height.key], "rule": "length x height"}}
            how = f"{_fmt(length.value)} ft x {_fmt(height.value)} ft = {_fmt(area)} sf (openings not subtracted)"
            if "framing.wall.interior" in have:
                g.suggestions.append(Suggestion(
                    f"{prefix}:frame", g.title, "framing.wall.interior", f"{g.title} - framing",
                    {"length_ft": _fmt(length.value), "height_ft": _fmt(height.value), "spacing_in": "16"},
                    {"length_ft": src_l, "height_ft": src_h, "spacing_in": {"default": True}},
                    f"{_fmt(length.value)} ft long, {_fmt(height.value)} ft high, studs at 16 in"))
            if "drywall.hang_finish" in have:
                g.suggestions.append(Suggestion(
                    f"{prefix}:drywall", g.title, "drywall.hang_finish", f"{g.title} - drywall",
                    {"wall_sf": _fmt(area)}, {"wall_sf": derived, "ceiling_sf": {"default": True}}, how))
            if "paint.walls" in have:
                g.suggestions.append(Suggestion(
                    f"{prefix}:paint", g.title, "paint.walls", f"{g.title} - paint",
                    {"wall_sf": _fmt(area), "coats": "2"}, {"wall_sf": derived, "coats": {"default": True}},
                    how + ", 2 coats"))
            groups.append(g)
        elif is_door and "width" in parts:
            first = by_key[f"{prefix}.width"]
            g = Group(_group_title(first))
            width = usable(f"{prefix}.width")
            if width is None:
                g.waiting = [first.label]
            elif "framing.header" in have:
                g.suggestions.append(Suggestion(
                    f"{prefix}:header", g.title, "framing.header", f"{g.title} - header",
                    {"opening_ft": _fmt(width.value), "count": "1"},
                    {"opening_ft": {"measurement": width.key}, "count": {"default": True}},
                    f"opening {_fmt(width.value)} ft wide"))
            groups.append(g)
        elif prefix == "room" and {"width", "depth"} <= parts:
            g = Group("Room")
            width, depth = usable("room.width"), usable("room.depth")
            if width is None or depth is None:
                g.waiting = [by_key[f"room.{p}"].label for p in ("width", "depth") if usable(f"room.{p}") is None]
            elif "paint.ceilings" in have:
                area = width.value * depth.value
                g.suggestions.append(Suggestion(
                    "room:ceiling", "Room", "paint.ceilings", "Room - ceiling paint",
                    {"ceiling_sf": _fmt(area), "coats": "2"},
                    {"ceiling_sf": {"derived": {"from": ["room.width", "room.depth"], "rule": "width x depth"}},
                     "coats": {"default": True}},
                    f"{_fmt(width.value)} ft x {_fmt(depth.value)} ft = {_fmt(area)} sf, 2 coats"))
            groups.append(g)
    return groups


def by_id(view, store) -> dict[str, Suggestion]:
    return {s.id: s for g in build(view, store) for s in g.suggestions}
