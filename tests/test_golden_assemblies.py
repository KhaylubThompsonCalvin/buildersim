import pathlib
from datetime import date
from decimal import Decimal

import pytest

from engine.models.price import PriceContext
from engine.packs import load_all
from engine.pricing import price_materials
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.takeoff import takeoff

ASSEMBLIES = pathlib.Path(__file__).parent.parent / "data" / "assemblies"
GOLDEN_BOOK = pathlib.Path(__file__).parent / "fixtures" / "golden_price_book.csv"
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_windows={"default": 3650})


@pytest.fixture(scope="module")
def packs():
    return load_all(ASSEMBLIES)


def test_every_pack_loads_and_validates(packs):
    assert len(packs) == 27


def test_every_pack_has_steps(packs):
    missing = [pid for pid, a in packs.items() if not a.steps]
    assert missing == []


def test_every_referenced_sku_exists_in_the_template_book(packs):
    template = pathlib.Path(__file__).parent.parent / "data" / "price_book.template.csv"
    known = set(LocalBookProvider.from_csv(template).rows)
    from tests.test_rate_packs import expand          # rate packs fill codes such as RATE-APTPAINT-{package}-{unit_type}
    unknown = {
        (pid, code) for pid, a in packs.items() for m in a.materials for code in expand(m.sku, a) if code not in known
    }
    assert unknown == set()


def test_golden_interior_wall(packs):
    """20ft x 9ft wall at 16in OC. Hand-verified once, then locked."""
    result = takeoff(packs["framing.wall.interior"],
                     {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    studs = next(m for m in result.materials if m.sku == "2X4-STUD")
    assert studs.qty_net == Decimal("16")
    assert studs.qty_with_waste == Decimal("18")

    chain = ProviderChain([LocalBookProvider.from_csv(GOLDEN_BOOK)])
    lines = price_materials(result.materials, chain, CTX)
    assert next(ln for ln in lines if ln.sku == "2X4-STUD").extended == Decimal("72.00")
    assert result.labor[0].hours == Decimal("8.100")


def test_golden_slab_on_grade(packs):
    """10ft x 20ft slab at 4in. Concrete rounds to the quarter yard."""
    result = takeoff(packs["concrete.slab"],
                     {"length_ft": 10, "width_ft": 20, "thickness_in": 4})
    conc = next(m for m in result.materials if m.sku == "CONC-3000")
    # 10*20*4/12/27 = 2.4691 cy; +8% = 2.6667; rounded up to the quarter = 2.75
    assert conc.qty_with_waste == Decimal("2.75")

    chain = ProviderChain([LocalBookProvider.from_csv(GOLDEN_BOOK)])
    lines = price_materials(result.materials, chain, CTX)
    assert next(ln for ln in lines if ln.sku == "CONC-3000").extended == Decimal("495.00")
