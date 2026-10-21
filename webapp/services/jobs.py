"""Durable job store behind the DemoStore-era frontend contracts.

Templates and routes keep the shapes they were built against (JobView with
.rollup/.report/.revisions/.measurements, RevisionView with sealed engine
objects); only the backing changed: SQLite rows plus immutable revision
snapshots priced through the real engine.

Trust rules preserved here:
- every revision stores the complete priced engine Job (frozen PriceRefs),
  the sealed Rollup, and the bid-time GapReport; reopening deserializes and
  NEVER consults today's prices or packs (criterion 6)
- Reprice is an explicit action that holds physical quantities fixed,
  re-resolves prices through the current chain, and appends a new revision
  (criterion 7); nothing reprices on read
- revisions and actuals are append-only: this module exposes no update or
  delete for them
- measurements keep the MeasurementRef gate: only confirmed/corrected rows
  feed the engine, and a rescan preserves human-verified rows
"""
from __future__ import annotations

import json
import pathlib
import shutil
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from engine.assemble import build_job
from engine.models.assembly import Assembly
from engine.models.job import Job as EngineJob
from engine.models.job import LaborLine, MaterialLine, WorkItem
from engine.models.price import BurdenStack, PriceContext
from engine.models.rollup import GapReport, Rollup
from engine.money import to_cents
from engine.packs import load_all
from engine.providers.base import ProviderChain
from engine.providers.bls_labor import BlsLaborProvider, load_crosswalk
from engine.providers.local_book import BookRow, LocalBookProvider
from engine.quality import assess
from engine.rollup import rollup as compute_rollup

from webapp.db import utcnow, local_date
from webapp.models import (
    ENGINE_SCHEMA_VERSION,
    Actual,
    BidRevision,
    Job,
    JobSettingsRow,
    Measurement,
    PriceBookEntry,
    User,
    WorkItemRow,
)
from webapp.viewmodels import MeasurementRef

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
DEMO_DATA = pathlib.Path(__file__).resolve().parent.parent / "demo_data"
_JOB_UUID_NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")

_RECORDED_SERIES = "OEUM003890000000047203103"

DEFAULT_SETTINGS = {
    "overhead_method": "per_labor_hour",
    "annual_overhead": "60000",
    "annual_billable_hours": "1500",
    "contingency_pct": "0.05",
    "target_margin_pct": "0.25",
    "material_tax_rate": "0",
    "labor_taxable": False,
    "staleness_windows": {"default": 90, "bls:oews": 730, "bls:ppi": 90},
}

DEFAULT_BURDEN = {
    "fica": "0.0765", "futa_suta": "0.019", "workers_comp": "0.12",
    "general_liability": "0.024", "benefits": "0.05",
}


def _recorded_fetch(series_id: str) -> dict:
    """Replay the recorded BLS response (offline, sourced, not invented)."""
    if series_id != _RECORDED_SERIES:
        raise LookupError(f"no recorded BLS response for {series_id}")
    return json.loads(
        (DEMO_DATA / "bls_oews_47-2031.json").read_text(encoding="utf-8"))


class RevisionView:
    """A sealed revision, deserialized lazily from its snapshot."""

    def __init__(self, row: BidRevision) -> None:
        self._row = row
        self._parsed: tuple[EngineJob, Rollup, GapReport] | None = None

    @property
    def number(self) -> int:
        return self._row.revision_number

    @property
    def label(self) -> str:
        return self._row.label

    @property
    def book_label(self) -> str:
        return self._row.book_label

    @property
    def priced_on(self) -> date:
        return self._row.priced_on

    @property
    def reason(self) -> str:
        return self._row.reason

    def _parse(self) -> tuple[EngineJob, Rollup, GapReport]:
        if self._parsed is None:
            snap = json.loads(self._row.snapshot_json)
            self._parsed = (
                EngineJob.model_validate(snap["job"]),
                Rollup.model_validate(snap["rollup"]),
                GapReport.model_validate(snap["report"]),
            )
        return self._parsed

    @property
    def job(self) -> EngineJob:
        return self._parse()[0]

    @property
    def rollup(self) -> Rollup:
        return self._parse()[1]

    @property
    def report(self) -> GapReport:
        return self._parse()[2]


class JobView:
    """The template/route-facing job object (DemoJob contract, DB-backed)."""

    def __init__(self, store: DbStore, row: Job) -> None:
        self._store = store
        self.row = row
        self.revisions = [RevisionView(r) for r in row.revisions]

    @property
    def slug(self) -> str:
        return self.row.public_id

    @property
    def name(self) -> str:
        return self.row.name

    @property
    def client(self) -> str | None:
        return self.row.client_name

    @property
    def status(self) -> str:
        return self.row.status

    @property
    def owner_user_id(self) -> int | None:
        return self.row.owner_user_id

    @property
    def current(self) -> RevisionView:
        return self.revisions[-1]

    @property
    def job(self) -> EngineJob:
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
    def measurements(self) -> list[MeasurementRef]:
        return [_ref_from_row(m) for m in self.row.measurements]

    @property
    def spec(self) -> dict:
        """Engine spec dict rebuilt from rows (test/back-compat surface)."""
        return self._store.spec_for(self.row)


def _ref_from_row(m: Measurement) -> MeasurementRef:
    return MeasurementRef(
        key=m.key, label=m.label, value=Decimal(m.value), unit=m.unit,
        source=m.source, method=m.method, captured_at=m.captured_at,
        confidence=m.confidence, verification_status=m.verification_status,
    )


class DbStore:
    """Session-scoped durable store. One instance per request/context."""

    def __init__(self, db: Session, packs: dict[str, Assembly],
                 crosswalk: dict[str, str], *, sample_wages: bool = False) -> None:
        """``sample_wages`` lets an unset carpenter rate fall back to the
        stored sample wage file (webapp/demo_data). Demo mode only; off by
        default so production never prices from it (owner, 2026-10-15)."""
        self.db = db
        self.packs = packs
        self._crosswalk = crosswalk
        self.sample_wages = sample_wages

    # -- pricing infrastructure ----------------------------------------------

    def _book_rows(self) -> dict[str, BookRow]:
        """Active rows only: a deactivated sku resolves unresolved."""
        rows: dict[str, BookRow] = {}
        for e in self.db.query(PriceBookEntry).filter_by(active=True).all():
            rows[e.sku] = BookRow(
                sku=e.sku, item=e.item, unit=e.unit,
                cost=Decimal(e.cost) if e.cost else None,
                supplier=e.supplier, quoted_on=e.quoted_on,
                confidence=e.confidence,
            )
        return rows

    def chain(self, book_rows: dict[str, BookRow] | None = None) -> ProviderChain:
        from webapp.services.labor_rates import (
            ContractorRateProvider,
            MissingRateProvider,
            get_rates,
        )
        providers = [
            LocalBookProvider(book_rows if book_rows is not None
                              else self._book_rows()),
            ContractorRateProvider(get_rates(self.db)),     # the contractor's own rates first
        ]
        if self.sample_wages:                               # demo mode only: the stored sample wage
            providers.append(BlsLaborProvider(fetch=_recorded_fetch, crosswalk=self._crosswalk))
        providers.append(MissingRateProvider())             # otherwise a named gap, never a number
        return ProviderChain(providers)

    def spec_for(self, row: Job) -> dict:
        settings = row.settings
        return {
            "id": str(uuid.uuid5(_JOB_UUID_NS, row.public_id)),
            "name": row.name, "client": row.client_name,
            "site_zip": row.site_zip,
            "settings": {
                "overhead_method": settings.overhead_method,
                "annual_overhead": settings.annual_overhead,
                "annual_billable_hours": settings.annual_billable_hours,
                "overhead_pct": settings.overhead_pct,
                "contingency_pct": settings.contingency_pct,
                "target_margin_pct": settings.target_margin_pct,
                "material_tax_rate": settings.material_tax_rate,
                "labor_taxable": settings.labor_taxable,
                "staleness_windows": json.loads(settings.staleness_windows_json),
            },
            "burden": json.loads(settings.burden_json),
            "work_items": [
                {"id": w.item_uuid, "name": w.name,
                 "assembly_id": w.assembly_id,
                 "inputs": json.loads(w.inputs_json),
                 "waste_pct_override": w.waste_pct_override}
                for w in row.work_items
            ],
        }

    def price_spec(self, spec: dict, priced_on: date,
                   book_rows: dict[str, BookRow] | None = None,
                   ) -> tuple[EngineJob, Rollup, GapReport]:
        chain = self.chain(book_rows)
        burden = BurdenStack.flat(**spec["burden"], as_of=priced_on)
        ctx = PriceContext(
            site_zip=spec["site_zip"], metro=None, as_of=priced_on,
            staleness_windows=spec["settings"]["staleness_windows"],
        )
        job = build_job(spec, self.packs, chain, lambda soc: burden, ctx)
        return job, compute_rollup(job), assess(job, priced_on)

    # -- revisions (append-only) ---------------------------------------------

    def _append_revision(self, row: Job, engine_job: EngineJob, r: Rollup,
                         report: GapReport, *, reason: str, label: str,
                         book_label: str, priced_on: date) -> BidRevision:
        number = len(row.revisions) + 1
        parent = row.revisions[-1] if row.revisions else None
        snapshot = json.dumps({
            "engine_schema_version": ENGINE_SCHEMA_VERSION,
            "job": engine_job.model_dump(mode="json"),
            "rollup": r.model_dump(mode="json"),
            "report": report.model_dump(mode="json"),
        })
        rev = BidRevision(
            job_id=row.id, revision_number=number,
            parent_revision_id=parent.id if parent else None,
            reason=reason, label=label, book_label=book_label,
            priced_on=priced_on, snapshot_json=snapshot,
            direct_cost=str(r.direct_cost), price=str(r.price) if r.price is not None else None,
            total=str(r.total) if r.total is not None else None,
            cost_only=r.cost_only, quality_score=str(report.score),
        )
        self.db.add(rev)
        row.revisions.append(rev)
        self.db.flush()
        return rev

    def price_and_append(self, row: Job, *, reason: str, label: str,
                        book_label: str, priced_on: date,
                        book_rows: dict[str, BookRow] | None = None) -> BidRevision:
        spec = self.spec_for(row)
        engine_job, r, report = self.price_spec(spec, priced_on, book_rows)
        return self._append_revision(
            row, engine_job, r, report, reason=reason, label=label,
            book_label=book_label, priced_on=priced_on)

    def reprice(self, view: JobView, *, priced_on: date | None = None) -> RevisionView:
        """Explicit Reprice (criterion 7): hold quantities, re-resolve prices,
        append a new revision. The parent revision is untouched."""
        priced_on = priced_on or local_date(utcnow())
        parent = view.current
        sealed = parent.job
        chain = self.chain()
        spec = self.spec_for(view.row)
        burden = BurdenStack.flat(**spec["burden"], as_of=priced_on)
        ctx = PriceContext(
            site_zip=sealed.site_zip, metro=None, as_of=priced_on,
            staleness_windows=spec["settings"]["staleness_windows"],
        )
        items: list[WorkItem] = []
        for item in sealed.work_items:
            if not item.valid:
                items.append(item)
                continue
            new_materials = []
            for line in item.material_lines:
                ref = chain.material(line.sku, ctx)
                extended = to_cents(line.qty * ref.value) if ref.included else None
                new_materials.append(MaterialLine(
                    sku=line.sku, description=line.description, qty=line.qty,
                    unit=ref.unit if ref.included else line.unit,
                    waste_pct=line.waste_pct, unit_cost=ref, extended=extended,
                ))
            new_labor = []
            for line in item.labor_lines:
                wage = chain.labor(line.soc_code, ctx)
                stack = burden
                burdened = extended = None
                if wage.included and stack.included:
                    burdened = to_cents(wage.value * stack.multiplier)
                    extended = to_cents(burdened * line.hours)
                new_labor.append(LaborLine(
                    trade=line.trade, soc_code=line.soc_code,
                    quantity=line.quantity,
                    productivity_hr_per=line.productivity_hr_per,
                    hours=line.hours, base_wage=wage, burden=stack,
                    burdened_rate=burdened, extended=extended,
                ))
            items.append(item.model_copy(update={
                "material_lines": new_materials, "labor_lines": new_labor}))
        repriced = sealed.model_copy(update={"work_items": items})
        r = compute_rollup(repriced)
        report = assess(repriced, priced_on)
        rev = self._append_revision(
            view.row, repriced, r, report, reason="repriced",
            label=f"Revision {len(view.row.revisions) + 1} (repriced)",
            book_label="Current price book", priced_on=priced_on)
        view.revisions.append(RevisionView(rev))
        return view.revisions[-1]

    # -- store operations (DemoStore contract) --------------------------------

    def view(self, row: Job) -> JobView:
        return JobView(self, row)

    def get(self, slug: str) -> JobView | None:
        row = self.db.query(Job).filter_by(public_id=slug).one_or_none()
        return self.view(row) if row else None

    def all_jobs(self) -> list[JobView]:
        return [self.view(r) for r in
                self.db.query(Job).order_by(Job.id).all()]

    @property
    def jobs(self) -> dict[str, JobView]:
        return {v.slug: v for v in self.all_jobs()}

    def create_job(self, name: str, client: str, site_zip: str,
                   owner: User | None = None) -> JobView:
        row = Job(
            public_id=f"job-{uuid.uuid4().hex[:6]}", name=name,
            client_name=client or None, site_zip=site_zip,
            owner_user_id=owner.id if owner else None,
        )
        self.db.add(row)
        self.db.flush()
        # New jobs copy the CURRENT persisted defaults; existing jobs keep
        # their own settings and sealed revisions stay frozen regardless.
        from webapp.services.settings import new_job_settings
        s, burden = new_job_settings(self.db)
        row.settings = JobSettingsRow(
            overhead_method=s["overhead_method"],
            annual_overhead=s["annual_overhead"],
            annual_billable_hours=s["annual_billable_hours"],
            overhead_pct=s.get("overhead_pct"),
            contingency_pct=s["contingency_pct"],
            target_margin_pct=s["target_margin_pct"],
            material_tax_rate=s["material_tax_rate"],
            labor_taxable=s["labor_taxable"],
            burden_json=json.dumps(burden),
            staleness_windows_json=json.dumps(s["staleness_windows"]),
        )
        self.price_and_append(
            row, reason="sealed", label="Original estimate",
            book_label="Price book", priced_on=local_date(utcnow()))
        return self.view(row)

    def set_status(self, view: JobView, status: str) -> None:
        """Lifecycle status only (draft, bid, won, lost, complete); it never
        touches pricing, revisions, or measurements."""
        from webapp.models import JOB_STATUSES
        if status not in JOB_STATUSES:
            raise ValueError(f"unknown job status {status!r}")
        view.row.status = status
        self.db.flush()

    def add_work_item(self, view: JobView, assembly_id: str, name: str,
                      inputs: dict, sources: dict | None = None) -> None:
        """Add one assembly with its inputs and reprice through the normal
        path. ``sources`` records where each input came from (a measurement
        key, typed on the form, a choice, or the pack default); it is stored
        beside the inputs and never read by the pricing engine."""
        row = view.row
        row.work_items.append(WorkItemRow(
            job_id=row.id, item_uuid=str(uuid.uuid4()),
            position=len(row.work_items) + 1, assembly_id=assembly_id,
            name=name, inputs_json=json.dumps(inputs),
            input_sources_json=json.dumps(sources) if sources else None,
        ))
        self.db.flush()
        self.price_and_append(
            row, reason="edited",
            label=f"Revision {len(row.revisions) + 1}",
            book_label="Price book", priced_on=local_date(utcnow()))
        view.revisions = [RevisionView(r) for r in row.revisions]

    # -- measurements ----------------------------------------------------------

    def simulate_scan(self, view: JobView, operator: User | None = None) -> None:
        """SIMULATED capture through the provider boundary. A rescan
        refreshes provisional rows only; human-verified rows survive."""
        from webapp.services.measurement import ingest
        ingest(self.db, self, view, provider_id="sim-roomplan", payload={},
               operator=operator, mode="replace_provisional")

    def confirm_measurement(self, view: JobView, key: str,
                            corrected_value: Decimal | None = None) -> None:
        for m in view.row.measurements:
            if m.key != key:
                continue
            if corrected_value is not None:
                m.value = str(corrected_value)
                m.verification_status = "corrected"
                m.method = "manual"
                m.source = "manual:web-form"
                m.confidence = "high"
            else:
                m.verification_status = "confirmed"
        self.db.flush()

    def add_manual_measurement(self, view: JobView, *, label: str,
                               value: Decimal, unit: str,
                               operator: User | None = None,
                               key: str | None = None) -> None:
        """Hand entry. ``key`` names a measurement the estimate understands
        (for example ``wall_a.length``); without one it is a free note
        (``manual.N``). Ingest never overwrites a human-verified key."""
        from webapp.services.measurement import ingest
        key = key or f"manual.{len(view.row.measurements) + 1}"
        ingest(self.db, self, view, provider_id="manual",
               payload={"key": key, "label": label, "value": str(value),
                        "unit": unit},
               operator=operator, mode="append")

    # -- actuals (append-only) -------------------------------------------------

    def record_actual(self, view: JobView, *, kind: str, value: Decimal,
                      unit: str, soc_code: str | None = None,
                      sku: str | None = None, note: str | None = None,
                      recorded_by: User | None = None) -> Actual:
        if kind not in ("labor_hours", "material_qty", "material_cost"):
            raise ValueError(f"unknown actual kind {kind!r}")
        if value <= 0:
            raise ValueError("actual value must be positive")
        actual = Actual(
            job_id=view.row.id, kind=kind, value=str(value), unit=unit,
            soc_code=soc_code, sku=sku, recorded_on=local_date(utcnow()),
            note=note,
            created_by_id=recorded_by.id if recorded_by else None,
        )
        self.db.add(actual)
        self.db.flush()
        return actual

    # -- misc contract surface -------------------------------------------------

    def assembly(self, assembly_id: str) -> Assembly | None:
        return self.packs.get(assembly_id)

    def assemblies_by_trade(self) -> dict[str, list[Assembly]]:
        grouped: dict[str, list[Assembly]] = {}
        for a in sorted(self.packs.values(), key=lambda a: (a.trade, a.name)):
            grouped.setdefault(a.trade, []).append(a)
        return grouped

    def price_book_rows(self) -> list[dict]:
        return [{
            "sku": e.sku, "item": e.item, "unit": e.unit, "cost": e.cost,
            "supplier": e.supplier,
            "quoted_on": e.quoted_on.isoformat() if e.quoted_on else None,
            "confidence": e.confidence, "book": "Price book",
        } for e in self.db.query(PriceBookEntry).order_by(PriceBookEntry.sku)]


def load_packs_and_crosswalk() -> tuple[dict[str, Assembly], dict[str, str]]:
    return (load_all(REPO_ROOT / "data" / "assemblies"),
            load_crosswalk(REPO_ROOT / "data" / "zip_cbsa.csv"))


def backup_database(database_path: str, label: str = "manual") -> pathlib.Path:
    """Timestamped copy under instance/Backups. Fail-closed callers refuse
    to proceed when this raises."""
    src = pathlib.Path(database_path)
    backups = src.parent / "Backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = utcnow().strftime("%Y%m%d-%H%M%S")
    dest = backups / f"{src.stem}-{stamp}-{label}{src.suffix}"
    shutil.copy2(src, dest)
    return dest


def scope_quantity(store: DbStore, item) -> str:
    """Physical quantities only, labeled from the pack's own input specs."""
    assembly = store.assembly(item.assembly_id)
    if assembly is None:
        return ""
    parts = []
    rate = getattr(assembly, "pricing", "cost") == "rate"
    for spec in assembly.inputs:
        raw = item.inputs.get(spec.key)
        if raw is None:
            continue
        if rate:                            # rate-card menus: short choice labels, no zero counts
            if spec.type == "choice":
                parts.append(f"{spec.label.split(' (')[0]}: {raw}")
                continue
            if str(raw) in ("0", "0.0") or raw == 0:
                continue
        unit = f" {spec.unit}" if spec.unit else ""
        parts.append(f"{spec.label} {raw}{unit}")
    return " · ".join(parts)
