"""Photo proof per unit (brother pilot, direction A, 2026-10-15).

A turnover crew is paid when the property manager can see each unit was done: a before and an
after photo per unit, plus condition photos (a heavy clean or damage) taken before that work is
charged, as the design partner's published terms require. Photos are the crew's ordinary job
photos with two extra facts: the unit and the stage.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from webapp.models import JobPhoto, WorkItemRow

STAGES = {"before": "Before", "after": "After", "condition": "Condition (heavy clean or damage)"}


class ProofError(ValueError):
    pass


def clean(unit: str | None, stage: str | None) -> tuple[str | None, str | None]:
    unit = (unit or "").strip()[:24] or None
    stage = (stage or "").strip().lower() or None
    if stage is not None and stage not in STAGES:
        raise ProofError("Pick before, after, or condition for the photo.")
    return unit, stage


def tag(db, photo: JobPhoto, unit: str, stage: str) -> None:
    photo.unit, photo.stage = clean(unit, stage)


@dataclass
class UnitProof:
    unit: str
    before: list[JobPhoto] = field(default_factory=list)
    after: list[JobPhoto] = field(default_factory=list)
    condition: list[JobPhoto] = field(default_factory=list)
    other: list[JobPhoto] = field(default_factory=list)       # a unit named but no stage yet

    @property
    def proved(self) -> bool:
        return bool(self.before and self.after)

    @property
    def has_photos(self) -> bool:
        return bool(self.before or self.after or self.condition or self.other)


@dataclass
class JobProof:
    units: list[UnitProof]
    untagged: list[JobPhoto]

    @property
    def proved_count(self) -> int:
        return sum(1 for u in self.units if u.proved)

    @property
    def with_photos(self) -> list[UnitProof]:
        return [u for u in self.units if u.has_photos]


NO_UNIT = "Unit not named"


def _natural(text: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


#: "Unit 204 - Apartment painting" names unit 204.
_UNIT_IN_NAME = re.compile(r"^\s*unit\s+([A-Za-z0-9][A-Za-z0-9-]*)", re.IGNORECASE)


def units_in_work(db, job_row) -> list[str]:
    """Units named by the job's work items, so a unit with no photos yet still counts."""
    names = db.query(WorkItemRow.name).filter_by(job_id=job_row.id).order_by(WorkItemRow.position).all()
    found = (_UNIT_IN_NAME.match(n) for (n,) in names)
    return list(dict.fromkeys(m.group(1)[:24] for m in found if m))


def for_job(db, job_row, staged_only: bool = False) -> JobProof:
    rows = db.query(JobPhoto).filter_by(job_id=job_row.id).order_by(JobPhoto.id).all()
    units: dict[str, UnitProof] = {name: UnitProof(name) for name in units_in_work(db, job_row)}
    untagged: list[JobPhoto] = []
    for p in rows:
        if staged_only and not p.stage:
            continue
        if not p.unit and not p.stage:
            untagged.append(p)
            continue
        name = p.unit or NO_UNIT
        u = units.setdefault(name, UnitProof(name))
        getattr(u, p.stage or "other").append(p)
    return JobProof(sorted(units.values(), key=lambda u: _natural(u.unit)), untagged)
