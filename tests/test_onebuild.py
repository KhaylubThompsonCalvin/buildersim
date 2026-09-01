from datetime import date

from engine.models.price import PriceContext
from engine.providers.onebuild import OneBuildProvider

CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_windows={"default": 90})


def test_stub_returns_none_without_a_key_so_the_chain_falls_through():
    provider = OneBuildProvider()
    assert provider.material("2X4-STUD", CTX) is None
    assert provider.labor("47-2031", CTX) is None


def test_stub_satisfies_the_provider_protocol():
    from engine.providers.base import PriceProvider

    assert isinstance(OneBuildProvider(), PriceProvider)
