"""Price a job spec and print the bid, the gaps, and the lineage."""
from __future__ import annotations

import argparse
import json
import pathlib
from datetime import date
from decimal import Decimal

from engine.assemble import build_job
from engine.models.price import BurdenStack, PriceContext
from engine.packs import load_all
from engine.providers.base import ProviderChain
from engine.providers.bls_labor import BlsLaborProvider, http_fetch, load_crosswalk
from engine.providers.local_book import LocalBookProvider
from engine.quality import assess
from engine.rollup import rollup

RULE = "-" * 78


def _money(v: Decimal | None) -> str:
    return "     --" if v is None else f"{v:>10,.2f}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Produce a bid from a job spec")
    parser.add_argument("job")
    parser.add_argument("--packs", default="data/assemblies")
    parser.add_argument("--book", default="data/price_book.template.csv")
    parser.add_argument(
        "--bls", action="store_true",
        help="resolve labor wages live from BLS OEWS (requires network)",
    )
    parser.add_argument("--crosswalk", default="data/zip_cbsa.csv")
    parser.add_argument("--bls-key", default=None, help="optional BLS registration key")
    args = parser.parse_args()

    spec = json.loads(pathlib.Path(args.job).read_text(encoding="utf-8"))
    packs = load_all(pathlib.Path(args.packs))

    providers = [LocalBookProvider.from_csv(pathlib.Path(args.book))]
    if args.bls:
        crosswalk = load_crosswalk(pathlib.Path(args.crosswalk))
        providers.append(
            BlsLaborProvider(
                fetch=lambda sid: http_fetch(sid, args.bls_key),
                crosswalk=crosswalk,
            )
        )
    chain = ProviderChain(providers)
    burden = BurdenStack.flat(**spec["burden"], as_of=date.today())
    ctx = PriceContext(
        site_zip=spec["site_zip"], metro=None, as_of=date.today(),
        staleness_windows={str(k): int(v) for k, v in
                           spec["settings"].get("staleness_windows", {"default": 90}).items()},
    )

    job = build_job(spec, packs, chain, lambda soc: burden, ctx)
    r = rollup(job)
    report = assess(job, ctx.as_of)

    print(f"\n{job.name}   ({job.site_zip})\n{RULE}")
    for item in job.work_items:
        flag = "" if item.valid else "  [EXCLUDED - INVALID]"
        print(f"{item.name}{flag}")
        if not item.valid:
            print(f"    {item.error}")
            continue
        for line in item.material_lines:
            mark = " " if line.extended is not None else "!"
            print(f"  {mark} {line.sku:<14}{line.qty:>9} {line.unit:<7}{_money(line.extended)}")
        for line in item.labor_lines:
            mark = " " if line.extended is not None else "!"
            print(f"  {mark} {line.trade:<14}{line.hours:>9} hr     {_money(line.extended)}")

    print(RULE)
    print(f"{'MATERIALS':<24}{_money(r.material_cost)}")
    print(f"{'LABOR':<24}{_money(r.labor_cost)}")
    print(f"{'DIRECT COST':<24}{_money(r.direct_cost)}")
    if r.cost_only:
        print(f"\n*** {r.cost_only_reason} ***")
    else:
        print(f"{'OVERHEAD':<24}{_money(r.overhead)}   "
              f"({r.total_labor_hours} hr x {r.overhead_rate:.2f}/hr)")
        print(f"{'CONTINGENCY':<24}{_money(r.contingency)}")
        print(f"{'BREAK EVEN':<24}{_money(r.break_even)}")
        print(f"{'PRICE':<24}{_money(r.price)}   "
              f"margin {r.margin_pct:.1%} - equivalent markup "
              f"{r.equivalent_markup_pct:.1%}")
        print(f"{'TAX':<24}{_money(r.tax)}")
        print(f"{'TOTAL':<24}{_money(r.total)}")

    print(f"\nDATA QUALITY  {report.score:.0%}   "
          f"{report.resolved_lines}/{report.total_lines} lines resolved"
          f"{'   [DEGRADED]' if report.degraded else ''}")
    if report.gaps:
        print("\nGAPS")
        for gap in report.gaps:
            print(f"  [{gap.kind}] {gap.where}: {gap.detail}")

    print(f"\nLINEAGE\n{RULE}")
    for item in job.work_items:
        for line in item.material_lines:
            ref = line.unit_cost
            print(f"  {line.sku:<14}{str(ref.value):<10}{ref.confidence:<12}"
                  f"{str(ref.as_of):<12}{ref.source}")
        for line in item.labor_lines:
            ref = line.base_wage
            print(f"  {line.trade:<14}{str(ref.value):<10}{ref.confidence:<12}"
                  f"{str(ref.as_of):<12}{ref.source}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
