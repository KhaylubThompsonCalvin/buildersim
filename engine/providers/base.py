"""The PriceProvider interface and the ordered resolution chain."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from engine.models.price import PriceContext, PriceRef


@runtime_checkable
class PriceProvider(Protocol):
    name: str

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        """Return a PriceRef, or None if this provider cannot answer."""

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        """Return a PriceRef, or None if this provider cannot answer."""


class ProviderChain:
    """Resolves through providers in order. Never returns None.

    Exhausting the chain yields an unresolved PriceRef, which is excluded
    from arithmetic and reported as a gap.
    """

    def __init__(self, providers: list[PriceProvider]) -> None:
        self.providers = providers

    def material(self, sku: str, ctx: PriceContext) -> PriceRef:
        for provider in self.providers:
            ref = provider.material(sku, ctx)
            if ref is not None:
                return ref
        return PriceRef.unresolved(
            unit="?", source="chain",
            rule=f"no provider returned a price for sku {sku!r}",
        )

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef:
        for provider in self.providers:
            ref = provider.labor(soc, ctx)
            if ref is not None:
                return ref
        return PriceRef.unresolved(
            unit="hr", source="chain",
            rule=f"no provider returned a wage for SOC {soc!r}",
        )
