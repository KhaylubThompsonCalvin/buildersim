import json
import pathlib
from datetime import date
from decimal import Decimal

import pytest

from engine.models.price import PriceContext
from engine.providers.bls_labor import BlsLaborProvider, http_fetch, resolve_metro

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_windows={"default": 90})


def _fetch(series_id: str) -> dict:
    return json.loads((FIXTURES / "bls_oews_47-2031.json").read_text(encoding="utf-8"))


def test_series_id_is_constructed_from_cbsa_and_soc():
    assert BlsLaborProvider.series_id("0038900", "47-2031") == "OEUM003890000000047203103"


def test_wage_resolves_with_full_provenance():
    provider = BlsLaborProvider(fetch=_fetch, crosswalk={"97201": "0038900"})
    ref = provider.labor("47-2031", CTX)
    assert ref.value == Decimal("32.14")
    assert ref.unit == "hr"
    assert ref.confidence == "confirmed"
    assert ref.source == "bls:oews:47-2031:0038900"
    assert "OEWS" in ref.rule


def test_returns_none_when_metro_unknown_so_chain_continues():
    ctx = PriceContext(site_zip="00000", metro=None, as_of=date(2026, 8, 9), staleness_windows={"default": 90})
    provider = BlsLaborProvider(fetch=_fetch, crosswalk={})
    assert provider.labor("47-2031", ctx) is None


def test_returns_none_on_api_error_so_chain_can_fall_back():
    def failing(series_id):
        return {"status": "REQUEST_NOT_PROCESSED", "Results": {}}

    provider = BlsLaborProvider(fetch=failing, crosswalk={"97201": "0038900"})
    assert provider.labor("47-2031", CTX) is None


def test_provides_no_materials():
    provider = BlsLaborProvider(fetch=_fetch, crosswalk={"97201": "0038900"})
    assert provider.material("2X4-STUD", CTX) is None


def test_resolve_metro_uses_crosswalk():
    assert resolve_metro("97201", {"97201": "0038900"}) == "0038900"
    assert resolve_metro("00000", {"97201": "0038900"}) is None


@pytest.mark.network
def test_live_bls_endpoint_returns_a_wage():
    """Excluded by default. Run with: pytest -m network"""
    payload = http_fetch(BlsLaborProvider.series_id("0038900", "47-2031"))
    assert payload["status"] == "REQUEST_SUCCEEDED"


@pytest.mark.network
def test_wage_is_an_hourly_rate_not_an_annual_salary():
    """The datatype code decides whether we get $37/hr or $77,940/yr.

    Getting it wrong is silent: the number parses, the confidence is
    'confirmed', the lineage looks right, and the bid is off by ~2000x. Only a
    plausibility bound catches it, so this asserts a range no US construction
    hourly wage falls outside of.

    Excluded by default. Run with: pytest -m network
    """
    provider = BlsLaborProvider(fetch=http_fetch, crosswalk={"97201": "0038900"})
    ref = provider.labor("47-2031", CTX)
    assert ref is not None
    assert Decimal("10") < ref.value < Decimal("200"), (
        f"{ref.value} is not an hourly wage; check the OEWS datatype code "
        f"(03 = mean hourly, 04 = mean annual)"
    )
