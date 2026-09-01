"""Demo data adapter - SAMPLE DATA priced through the REAL engine.

This module is the stand-in for the future persistence layer. Every number it
shows is genuinely computed by ``engine`` from labeled fixture sources:

- material prices: the demo price books in ``webapp/demo_data/`` (the golden
  fixture book and a June sample variant, both clearly sample suppliers)
- carpenter wages: a RECORDED real BLS OEWS response (SOC 47-2031, Portland
  metro) replayed offline - sourced data, not an invention
- everything unsourced (drywall SKUs, mason/drywall wages): stays
  ``unresolved``, excluded from arithmetic, and surfaces as named gaps - exactly as in production

Nothing here persists. The store is in-process memory, lost on restart, and
the UI says so on every page. When SQLAlchemy persistence lands (Plan 2 spec),
this adapter is replaced and the templates/view models stay.
"""
from __future__ import annotations

import json
import pathlib
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from engine.assemble import build_job
from engine.models.assembly import Assembly
from engine.models.job import Job, WorkItem
from engine.models.price import BurdenStack, PriceContext
from engine.models.rollup import GapReport, Rollup
from engine.packs import load_all
from engine.providers.base import ProviderChain
from engine.providers.bls_labor import BlsLaborProvider, load_crosswalk
from engine.providers.local_book import LocalBookProvider
from engine.quality import assess
from engine.rollup import rollup

from webapp.viewmodels import MeasurementRef

DEMO_DATA = pathlib.Path(__file__).parent / "demo_data"
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

DEMO_NOTICE = "Demo workspace: sample data throughout. Nothing is saved."

#: The one recorded BLS series available offline (carpenter, Portland metro).
_RECORDED_SERIES = "OEUM003890000000047203103"

DEMO_SETTINGS = {
    "overhead_method": "per_labor_hour",
    "annual_overhead": "60000",
    "annual_billable_hours": "1500",
    "contingency_pct": "0.05",
    "target_margin_pct": "0.25",
    "material_tax_rate": "0",
    "labor_taxable": False,
    "staleness_days": 90,
}

DEMO_BURDEN = {
    "fica": "0.0765",
    "futa_suta": "0.019",
    "workers_comp": "0.12",
    "general_liability": "0.024",
    "benefits": "0.05",
}


def _recorded_fetch(series_id: str) -> dict:
    """Replay the recorded BLS response for the one series we captured.

    Any other series is a miss -> provider returns None -> unresolved gap.
    """
    if series_id != _RECORDED_SERIES:
        raise LookupError(f"no recorded BLS response for {series_id}")
    return json.loads(
        (DEMO_DATA / "bls_oews_47-2031.json").read_text(encoding="utf-8")
    )


@dataclass(frozen=True)
class Revision:
    """One immutable priced pass over a job spec."""

    number: int
    label: str                 # "Original estimate" / "Revision 2"
    book_label: str
    priced_on: date
    job: Job
    rollup: Rollup
    report: GapReport


@dataclass
class DemoJob:
    """A job in the in-memory demo store, with its priced revisions."""

    slug: str
    spec: dict
    status: str                # draft | bid | won
    revisions: list[Revision] = field(default_factory=list)
    measurements: list[MeasurementRef] = field(default_factory=list)

    @property
    def current(self) -> Revision:
        return self.revisions[-1]

    # Convenience passthroughs for templates and the proposal serializer.
    @property
    def job(self) -> Job:
        return self.current.job

    @property
    def rollup(self) -> Rollup:
        return self.current.rollup

    @property
    def report(self) -> GapReport:
        return self.current.report

    @property
    def revision_number(self) -> int:
        return self.current.number

    @property
    def priced_on(self) -> date:
        return self.current.priced_on

    @property
    def name(self) -> str:
        return self.spec["name"]

    @property
    def client(self) -> str | None:
        return self.spec.get("client")


class DemoStore:
    """In-memory demo dataset. Deterministic; rebuilt on every app start."""

    def __init__(self) -> None:
        self.packs: dict[str, Assembly] = load_all(REPO_ROOT / "data" / "assemblies")
        self._crosswalk = load_crosswalk(REPO_ROOT / "data" / "zip_cbsa.csv")
        self._books = {
            "june": (DEMO_DATA / "demo_price_book_june.csv", "Sample book - June"),
            "august": (DEMO_DATA / "demo_price_book.csv", "Sample book - August"),
        }
        self.jobs: dict[str, DemoJob] = {}
        self._seed()

    # -- engine wiring --------------------------------------------------------

    def _chain(self, book_key: str) -> ProviderChain:
        book_path, _ = self._books[book_key]
        return ProviderChain([
            LocalBookProvider.from_csv(book_path),
            BlsLaborProvider(fetch=_recorded_fetch, crosswalk=self._crosswalk),
        ])

    def price(self, spec: dict, book_key: str, priced_on: date) -> tuple[Job, Rollup, GapReport]:
        """Price a job spec through the real engine. The only math path."""
        chain = self._chain(book_key)
        burden = BurdenStack.flat(**spec["burden"], as_of=priced_on)
        ctx = PriceContext(
            site_zip=spec["site_zip"], metro=None, as_of=priced_on,
            staleness_days=int(spec["settings"].get("staleness_days", 90)),
        )
        job = build_job(spec, self.packs, chain, lambda soc: burden, ctx)
        return job, rollup(job), assess(job, priced_on)

    def add_revision(self, demo_job: DemoJob, book_key: str, priced_on: date,
                     label: str | None = None) -> Revision:
        number = len(demo_job.revisions) + 1
        job, r, report = self.price(demo_job.spec, book_key, priced_on)
        _, book_label = self._books[book_key]
        rev = Revision(
            number=number,
            label=label or ("Original estimate" if number == 1 else f"Revision {number}"),
            book_label=book_label,
            priced_on=priced_on,
            job=job, rollup=r, report=report,
        )
        demo_job.revisions.append(rev)
        return rev

    # -- store operations used by routes -------------------------------------

    def get(self, slug: str) -> DemoJob | None:
        return self.jobs.get(slug)

    def create_job(self, name: str, client: str, site_zip: str) -> DemoJob:
        slug = f"job-{uuid.uuid4().hex[:6]}"
        spec = {
            "name": name, "client": client, "site_zip": site_zip,
            "settings": dict(DEMO_SETTINGS), "burden": dict(DEMO_BURDEN),
            "work_items": [],
        }
        demo_job = DemoJob(slug=slug, spec=spec, status="draft")
        self.add_revision(demo_job, "august", date(2026, 8, 30))
        self.jobs[slug] = demo_job
        return demo_job

    def add_work_item(self, demo_job: DemoJob, assembly_id: str, name: str,
                      inputs: dict) -> None:
        demo_job.spec["work_items"].append(
            {"name": name, "assembly_id": assembly_id, "inputs": inputs}
        )
        self.add_revision(
            demo_job, "august", date(2026, 8, 30),
            label=f"Revision {len(demo_job.revisions) + 1}"
            if demo_job.revisions else None,
        )

    def confirm_measurement(self, demo_job: DemoJob, key: str,
                            corrected_value: Decimal | None = None) -> None:
        """Mark a measurement confirmed (or corrected with a new value)."""
        updated: list[MeasurementRef] = []
        for m in demo_job.measurements:
            if m.key != key:
                updated.append(m)
            elif corrected_value is not None:
                updated.append(m.model_copy(update={
                    "value": corrected_value,
                    "verification_status": "corrected",
                    "method": "manual",
                    "source": "manual:web-form",
                    "confidence": "high",
                }))
            else:
                updated.append(m.model_copy(update={"verification_status": "confirmed"}))
        demo_job.measurements = updated

    def simulate_scan(self, demo_job: DemoJob) -> None:
        """Attach the SIMULATED capture fixtures to a job.

        These are sample values from a pretend RoomPlan pass, labeled as such
        end to end. They cannot feed the engine until a person confirms them.

        A rescan refreshes PROVISIONAL values only: anything a person has
        confirmed, corrected, or entered by hand is kept. Human-verified
        information never disappears silently.
        """
        stamp = datetime(2026, 8, 30, 9, 30)
        kept = [m for m in demo_job.measurements if m.usable]
        kept_keys = {m.key for m in kept}
        fresh = [
            MeasurementRef(
                key="wall_a.length", label="Wall A - length",
                value=Decimal("12.06"), unit="ft",
                source="sim:roomplan:demo-device", method="lidar_roomplan",
                captured_at=stamp, confidence="high",
                verification_status="unverified",
            ),
            MeasurementRef(
                key="wall_a.height", label="Wall A - height",
                value=Decimal("9.0"), unit="ft",
                source="sim:roomplan:demo-device", method="lidar_roomplan",
                captured_at=stamp, confidence="high",
                verification_status="unverified",
            ),
            MeasurementRef(
                key="wall_b.length", label="Wall B - length",
                value=Decimal("10.4"), unit="ft",
                source="sim:rgb-depth:demo-device", method="rgb_metric_depth",
                captured_at=stamp, confidence="low",
                verification_status="unverified",
            ),
        ]
        demo_job.measurements = kept + [
            m for m in fresh if m.key not in kept_keys
        ]

    # -- helpers used by templates / serializers ------------------------------

    def assembly(self, assembly_id: str) -> Assembly | None:
        return self.packs.get(assembly_id)

    def assemblies_by_trade(self) -> dict[str, list[Assembly]]:
        grouped: dict[str, list[Assembly]] = {}
        for a in sorted(self.packs.values(), key=lambda a: (a.trade, a.name)):
            grouped.setdefault(a.trade, []).append(a)
        return grouped

    def price_book_rows(self) -> list[dict]:
        """Current demo book rows for the /price-book page."""
        import csv
        path, label = self._books["august"]
        with path.open(newline="", encoding="utf-8") as fh:
            rows = [dict(r) for r in csv.DictReader(fh)]
        for row in rows:
            row["book"] = label
        return rows

    # -- seed data ------------------------------------------------------------

    def _seed(self) -> None:
        kitchen = DemoJob(
            slug="kitchen-smith",
            spec={
                "name": "Kitchen remodel - Smith", "client": "Smith",
                "site_zip": "97201",
                "settings": dict(DEMO_SETTINGS), "burden": dict(DEMO_BURDEN),
                "work_items": [
                    {"name": "North wall", "assembly_id": "framing.wall.interior",
                     "inputs": {"length_ft": 20, "height_ft": 9, "spacing_in": 16}},
                    {"name": "Slab patch", "assembly_id": "concrete.slab",
                     "inputs": {"length_ft": 10, "width_ft": 20, "thickness_in": 4}},
                ],
            },
            status="bid",
        )
        self.add_revision(kitchen, "june", date(2026, 6, 20), "Original estimate")
        self.add_revision(kitchen, "august", date(2026, 8, 20), "Revision 2 - repriced")
        stamp = datetime(2026, 6, 18, 14, 5)
        kitchen.measurements = [
            MeasurementRef(
                key="north_wall.length", label="North wall - length",
                value=Decimal("20.0"), unit="ft", source="laser:demo-glm50",
                method="laser", captured_at=stamp, confidence="high",
                verification_status="confirmed",
            ),
            MeasurementRef(
                key="north_wall.height", label="North wall - height",
                value=Decimal("9.0"), unit="ft", source="laser:demo-glm50",
                method="laser", captured_at=stamp, confidence="high",
                verification_status="confirmed",
            ),
            MeasurementRef(
                key="slab.length", label="Slab patch - length",
                value=Decimal("10.0"), unit="ft", source="manual:web-form",
                method="manual", captured_at=stamp, confidence="high",
                verification_status="confirmed",
            ),
        ]

        drywall = DemoJob(
            slug="basement-chen",
            spec={
                "name": "Basement drywall - Chen", "client": "Chen",
                "site_zip": "97201",
                "settings": dict(DEMO_SETTINGS), "burden": dict(DEMO_BURDEN),
                "work_items": [
                    {"name": "Basement walls", "assembly_id": "drywall.hang_finish",
                     "inputs": {"wall_sf": 640, "ceiling_sf": 0}},
                ],
            },
            status="draft",
        )
        self.add_revision(drywall, "august", date(2026, 8, 28))

        deck = DemoJob(
            slug="deck-ngo",
            spec={
                "name": "Deck repair - Ngo", "client": "Ngo",
                "site_zip": "97201",
                "settings": {**DEMO_SETTINGS,
                             "annual_overhead": None,
                             "annual_billable_hours": None},
                "burden": dict(DEMO_BURDEN),
                "work_items": [
                    {"name": "Joist sister", "assembly_id": "framing.floor.joists",
                     "inputs": {"span_ft": 12, "width_ft": 10, "spacing_in": 16}},
                ],
            },
            status="draft",
        )
        self.add_revision(deck, "august", date(2026, 8, 29))

        for j in (kitchen, drywall, deck):
            self.jobs[j.slug] = j


def scope_quantity(store: DemoStore, item: WorkItem) -> str:
    """Physical quantities only, labeled from the pack's own input specs."""
    assembly = store.assembly(item.assembly_id)
    if assembly is None:
        return ""
    parts = []
    for spec in assembly.inputs:
        raw = item.inputs.get(spec.key)
        if raw is None:
            continue
        unit = f" {spec.unit}" if spec.unit else ""
        parts.append(f"{spec.label} {raw}{unit}")
    return " · ".join(parts)
