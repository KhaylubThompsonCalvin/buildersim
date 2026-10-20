"""Rate-card packs for apartment turnovers (2026-10-15), from the design partner's published service pages
(supremecommercialpainters.com, research run manors-20261015-039a4c).

REQ-RP1 Four rate packs load: apartment painting (unit type x package), turnover cleaning, cabinets, add-ons.
REQ-RP2 The rate card file prices every rate code the packs can produce, at the published price, dated and sourced.
REQ-RP3 Golden quotes match the published menu exactly (no markup).
REQ-RP4 A whole turnover job of rate lines prices to the sum of its lines through the real app.
"""
from __future__ import annotations

import csv
import itertools
import pathlib
import re
from datetime import date
from decimal import Decimal

import pytest

from engine.models.price import PriceContext
from engine.packs import load_all
from engine.pricing import price_materials
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.takeoff import takeoff

REPO = pathlib.Path(__file__).resolve().parents[1]
CARD = REPO / "data" / "rate_cards" / "supreme_commercial_painters_2026-10-15.csv"
RATE_PACKS = ["turnover.apartment_paint", "turnover.cleaning", "turnover.cabinets", "turnover.addons"]
CTX = PriceContext(site_zip="97006", metro="0038900", as_of=date(2026, 10, 15), staleness_windows={"default": 3650})


@pytest.fixture(scope="module")
def packs():
    return load_all(REPO / "data" / "assemblies")


def expand(sku: str, assembly) -> list[str]:
    names = re.findall(r"\{(\w+)\}", sku)
    if not names:
        return [sku]
    options = [[str(c).upper() for c in next(i for i in assembly.inputs if i.key == n).choices] for n in names]
    return [sku.format(**dict(zip(names, combo))) for combo in itertools.product(*options)]


def priced(packs, pid, inputs):
    r = takeoff(packs[pid], inputs)
    return price_materials(r.materials, ProviderChain([LocalBookProvider.from_csv(CARD)]), CTX)


def test_rate_packs_load_and_are_rate_priced(packs):
    for pid in RATE_PACKS:
        assert packs[pid].pricing == "rate" and packs[pid].sources, pid


def test_the_rate_card_prices_every_code_the_packs_can_make(packs):
    rows = list(csv.DictReader(CARD.open(encoding="utf-8")))
    book = {r["sku"]: r for r in rows}
    codes = {code for pid in RATE_PACKS for m in packs[pid].materials for code in expand(m.sku, packs[pid])}
    assert codes <= set(book), codes - set(book)
    for r in rows:
        assert r["cost"] and r["quoted_on"] == "2026-10-15" and r["confidence"] == "confirmed" and "supremecommercialpainters.com" in r["supplier"]


def test_golden_quotes_match_the_published_menu(packs):
    # Walls & Trim 2x1 = $725 each; four units = $2,900.
    (line,) = priced(packs, "turnover.apartment_paint", {"unit_type": "2x1", "package": "walls-trim", "units": 4})
    assert line.extended == Decimal("2900.00") and line.rate
    # Turnover cleaning 3x2 = $250.
    (clean,) = [ln for ln in priced(packs, "turnover.cleaning", {"unit_type": "3x2", "units": 1, "heavy_cleans": 0}) if ln.qty]
    assert clean.extended == Decimal("250.00")
    # Add-ons: 3 doors repainted ($15), 1 color change ($10 per door), 2 drywall repairs ($25), 1 accent wall ($125).
    lines = priced(packs, "turnover.addons", {"doors_repainted": 3, "door_color_changes": 1, "accent_walls": 1, "drywall_repairs": 2,
                                              "door_wipes": 0, "window_treatments": 0, "heavy_cleans": 0})
    assert sum(ln.extended for ln in lines) == Decimal("230.00")


def test_a_turnover_job_prices_to_the_sum_of_its_lines(app):
    from webapp.services import pricebook
    from webapp.services.jobs import DbStore
    db = app.extensions["session_factory"]()
    store = DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])
    pricebook.import_csv(db, CARD.read_text(encoding="utf-8"), user=None)
    db.commit()
    view = store.create_job("Turnover - Oak Ridge Apartments unit 204", "Oak Ridge PM", "97006")
    store.add_work_item(view, "turnover.apartment_paint", "Unit 204 paint", {"unit_type": "2x1", "package": "walls-trim", "units": 1})
    store.add_work_item(view, "turnover.addons", "Unit 204 add-ons", {"doors_repainted": 3, "door_color_changes": 0, "accent_walls": 0,
                                                                       "drywall_repairs": 2, "door_wipes": 0, "window_treatments": 0, "heavy_cleans": 0})
    db.commit()
    v = store.get(view.slug)
    assert v.rollup.total == Decimal("820.00")        # 725 + 3 x 15 + 2 x 25, exactly as published
