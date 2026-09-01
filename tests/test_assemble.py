import json
import pathlib
from datetime import date
from decimal import Decimal

from engine.assemble import build_job
from engine.models.price import BurdenStack, PriceContext
from engine.packs import load_all
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.quality import assess
from engine.rollup import rollup

ROOT = pathlib.Path(__file__).parent.parent
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_windows={"default": 3650})


def _build(spec_overrides=None):
    spec = json.loads((ROOT / "examples" / "job_kitchen.json").read_text(encoding="utf-8"))
    if spec_overrides:
        spec.update(spec_overrides)
    packs = load_all(ROOT / "data" / "assemblies")
    chain = ProviderChain([
        LocalBookProvider.from_csv(
            pathlib.Path(__file__).parent / "fixtures" / "golden_price_book.csv"
        )
    ])
    burden = BurdenStack.flat(**spec["burden"], as_of=date(2026, 8, 1))
    return build_job(spec, packs, chain, lambda soc: burden, CTX)


def test_builds_a_job_with_both_work_items():
    job = _build()
    assert len(job.work_items) == 2
    assert all(item.pack_hash for item in job.work_items)


def test_invalid_inputs_mark_the_item_not_the_job():
    job = _build({"work_items": [
        {"name": "Bad wall", "assembly_id": "framing.wall.interior",
         "inputs": {"length_ft": 20, "spacing_in": 18}},
    ]})
    assert job.work_items[0].valid is False
    assert "spacing_in" in job.work_items[0].error


def test_invalid_item_is_excluded_from_the_rollup_and_named_as_a_gap():
    job = _build({"work_items": [
        {"name": "Good wall", "assembly_id": "framing.wall.interior",
         "inputs": {"length_ft": 20}},
        {"name": "Bad wall", "assembly_id": "framing.wall.interior",
         "inputs": {"length_ft": 20, "spacing_in": 18}},
    ]})
    report = assess(job, date(2026, 8, 9))
    assert any(g.kind == "invalid_item" for g in report.gaps)
    assert rollup(job).direct_cost > Decimal("0")
