"""Price intelligence provider boundary.

External providers are NONFUNCTIONAL without owner credentials: absent
configuration they report their honest status and raise on use. No
provider here ever fabricates a price, and nothing in this module makes
a network request in this repository's current state (live adapters are
a future owner-gated step behind this same interface)."""
from __future__ import annotations

import os
from dataclasses import dataclass


class ProviderNotConfigured(Exception):
    pass


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    label: str
    kind: str          # internal | supplier | retailer | market | benchmark
    status: str        # short honest status line for the panel
    configured: bool
    env_vars: tuple[str, ...] = ()  # names only, never values


class _ExternalStub:
    """Shared behavior for not-yet-live external adapters."""

    info: ProviderInfo

    def search(self, query: str, location_zip: str | None = None):
        raise ProviderNotConfigured(
            f"{self.info.label}: {self.info.status}")

    def quote(self, provider_ref: str, location_zip: str | None = None):
        raise ProviderNotConfigured(
            f"{self.info.label}: {self.info.status}")


class InternalBookProvider:
    info = ProviderInfo(
        id="internal", label="Internal price book", kind="internal",
        status="Active", configured=True)


class SupplierCsvProvider:
    info = ProviderInfo(
        id="supplier_csv", label="Supplier CSV import", kind="supplier",
        status="Active", configured=True)


class LowesProvider(_ExternalStub):
    ENV_KEYS = ("BUILDERSIM_LOWES_CLIENT_ID", "BUILDERSIM_LOWES_CLIENT_SECRET")

    @property
    def info(self) -> ProviderInfo:
        configured = all(os.environ.get(k) for k in self.ENV_KEYS)
        return ProviderInfo(
            id="lowes", label="Lowe's API", kind="retailer",
            status=("Configured (live adapter not yet implemented)"
                    if configured
                    else "Not configured: owner onboarding/credential "
                         "required"),
            configured=configured, env_vars=self.ENV_KEYS)


class OneBuildProvider(_ExternalStub):
    ENV_KEYS = ("BUILDERSIM_1BUILD_API_KEY",)

    @property
    def info(self) -> ProviderInfo:
        configured = all(os.environ.get(k) for k in self.ENV_KEYS)
        return ProviderInfo(
            id="onebuild", label="1build", kind="market",
            status=("Configured (live adapter not yet implemented)"
                    if configured
                    else "Owner decision required (paid service; "
                         "not configured)"),
            configured=configured, env_vars=self.ENV_KEYS)


class BenchmarkProvider(_ExternalStub):
    ENV_KEYS = ("BUILDERSIM_BENCHMARK_LICENSE_KEY",)

    @property
    def info(self) -> ProviderInfo:
        configured = all(os.environ.get(k) for k in self.ENV_KEYS)
        return ProviderInfo(
            id="benchmark", label="RSMeans / benchmark", kind="benchmark",
            status=("Configured (live adapter not yet implemented)"
                    if configured
                    else "Not configured (benchmark/reference option; "
                         "never a purchase price)"),
            configured=configured, env_vars=self.ENV_KEYS)


def all_providers() -> list:
    return [InternalBookProvider(), SupplierCsvProvider(), LowesProvider(),
            OneBuildProvider(), BenchmarkProvider()]


def provider_panel(*, production: bool = False) -> list[ProviderInfo]:
    """Production lists only the providers that work today; the external
    adapters (no live adapter exists yet) stay out of a real workspace."""
    return [p.info for p in all_providers()
            if not (production and isinstance(p, _ExternalStub))]
