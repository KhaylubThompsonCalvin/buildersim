"""1build provider stub.

Implements the PriceProvider interface and returns None until an API key is
configured, so it can sit at the head of the chain without changing behaviour.
Wiring the GraphQL client is sub-project 5.
"""
from __future__ import annotations

from engine.models.price import PriceContext, PriceRef


class OneBuildProvider:
    name = "1build"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        if not self.configured:
            return None
        raise NotImplementedError("1build client lands in sub-project 5")

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        if not self.configured:
            return None
        raise NotImplementedError("1build client lands in sub-project 5")
