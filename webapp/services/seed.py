"""Demo seed: the sample dataset, persisted and priced through the engine.

Same honest fixtures as the frontend phase: golden-book materials, one
recorded BLS wage, everything unsourced left unresolved and gapped. Used by
development mode and the test suite; production databases are never seeded.
"""
from __future__ import annotations

import json
from datetime import date, datetime

from engine.providers.local_book import LocalBookProvider

from webapp.models import Job, JobSettingsRow, Measurement, PriceBookEntry
from webapp.services.jobs import (
    DEFAULT_BURDEN,
    DEFAULT_SETTINGS,
    DEMO_DATA,
    DbStore,
)


def seed_price_book(db) -> None:
    if db.query(PriceBookEntry).count():
        return
    rows = LocalBookProvider.from_csv(DEMO_DATA / "demo_price_book.csv").rows
    for r in rows.values():
        db.add(PriceBookEntry(
            sku=r.sku, item=r.item, unit=r.unit,
            cost=str(r.cost) if r.cost is not None else None,
            supplier=r.supplier, quoted_on=r.quoted_on,
            confidence=r.confidence,
        ))
    db.flush()


def _mk_job(db, *, slug: str, name: str, client: str, zip_code: str,
            status: str, items: list[dict],
            settings_overrides: dict | None = None) -> Job:
    row = Job(public_id=slug, name=name, client_name=client,
              site_zip=zip_code, status=status)
    db.add(row)
    db.flush()
    s = dict(DEFAULT_SETTINGS)
    s.update(settings_overrides or {})
    row.settings = JobSettingsRow(
        overhead_method=s["overhead_method"],
        annual_overhead=s["annual_overhead"],
        annual_billable_hours=s["annual_billable_hours"],
        overhead_pct=None,
        contingency_pct=s["contingency_pct"],
        target_margin_pct=s["target_margin_pct"],
        material_tax_rate=s["material_tax_rate"],
        labor_taxable=s["labor_taxable"],
        burden_json=json.dumps(DEFAULT_BURDEN),
        staleness_windows_json=json.dumps(s["staleness_windows"]),
    )
    from webapp.models import WorkItemRow
    import uuid as _uuid
    for i, item in enumerate(items, start=1):
        row.work_items.append(WorkItemRow(
            job_id=row.id, item_uuid=str(_uuid.uuid4()), position=i,
            assembly_id=item["assembly_id"], name=item["name"],
            inputs_json=json.dumps(item["inputs"]),
        ))
    db.flush()
    return row


def seed_demo_jobs(store: DbStore) -> None:
    db = store.db
    if db.query(Job).count():
        return
    seed_price_book(db)
    june_rows = LocalBookProvider.from_csv(
        DEMO_DATA / "demo_price_book_june.csv").rows

    kitchen = _mk_job(
        db, slug="kitchen-smith", name="Kitchen remodel - Smith",
        client="Smith", zip_code="97201", status="bid",
        items=[
            {"name": "North wall", "assembly_id": "framing.wall.interior",
             "inputs": {"length_ft": 20, "height_ft": 9, "spacing_in": 16}},
            {"name": "Slab patch", "assembly_id": "concrete.slab",
             "inputs": {"length_ft": 10, "width_ft": 20, "thickness_in": 4}},
        ])
    store.price_and_append(
        kitchen, reason="sealed", label="Original estimate",
        book_label="Sample book - June", priced_on=date(2026, 6, 20),
        book_rows=june_rows)
    store.price_and_append(
        kitchen, reason="repriced", label="Revision 2 (repriced)",
        book_label="Sample book - August", priced_on=date(2026, 8, 20))
    stamp = datetime(2026, 6, 18, 14, 5)
    for key, label, value in (
        ("north_wall.length", "North wall - length", "20.0"),
        ("north_wall.height", "North wall - height", "9.0"),
        ("slab.length", "Slab patch - length", "10.0"),
    ):
        kitchen.measurements.append(Measurement(
            job_id=kitchen.id, key=key, label=label, value=value, unit="ft",
            source="laser:demo-glm50", method="laser", captured_at=stamp,
            confidence="high", verification_status="confirmed",
        ))

    basement = _mk_job(
        db, slug="basement-chen", name="Basement drywall - Chen",
        client="Chen", zip_code="97201", status="draft",
        items=[{"name": "Basement walls", "assembly_id": "drywall.hang_finish",
                "inputs": {"wall_sf": 640, "ceiling_sf": 0}}])
    store.price_and_append(
        basement, reason="sealed", label="Original estimate",
        book_label="Sample book - August", priced_on=date(2026, 8, 28))

    deck = _mk_job(
        db, slug="deck-ngo", name="Deck repair - Ngo", client="Ngo",
        zip_code="97201", status="draft",
        items=[{"name": "Joist sister", "assembly_id": "framing.floor.joists",
                "inputs": {"span_ft": 12, "width_ft": 10, "spacing_in": 16}}],
        settings_overrides={"annual_overhead": None,
                            "annual_billable_hours": None})
    store.price_and_append(
        deck, reason="sealed", label="Original estimate",
        book_label="Sample book - August", priced_on=date(2026, 8, 29))
    db.flush()
