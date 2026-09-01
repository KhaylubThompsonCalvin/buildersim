"""The traceability atom. Every monetary value in the system carries a PriceRef."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Confidence = Literal["confirmed", "escalated", "seed", "unresolved"]

#: Only these confidences participate in arithmetic. This frozenset is the
#: single enforcement point for the spec's exclusion rule.
INCLUDED_CONFIDENCES = frozenset({"confirmed", "escalated"})


class PriceRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: Decimal | None
    unit: str
    source: str
    as_of: date | None
    confidence: Confidence
    rule: str

    @property
    def included(self) -> bool:
        """True when this value may participate in arithmetic."""
        return self.confidence in INCLUDED_CONFIDENCES and self.value is not None

    def is_stale(self, today: date, window_days: int) -> bool:
        if self.as_of is None:
            return False
        return (today - self.as_of).days > window_days

    @classmethod
    def unresolved(cls, unit: str, source: str, rule: str) -> PriceRef:
        return cls(
            value=None, unit=unit, source=source, as_of=None,
            confidence="unresolved", rule=rule,
        )


class BurdenStack(BaseModel):
    """Labor burden components as fractions of base wage.

    workers_comp is rated per trade and therefore keyed by SOC code upstream,
    never applied as a single company-wide figure.
    """

    model_config = ConfigDict(frozen=True)

    fica: PriceRef
    futa_suta: PriceRef
    workers_comp: PriceRef
    general_liability: PriceRef
    benefits: PriceRef

    @property
    def components(self) -> tuple[PriceRef, ...]:
        return (self.fica, self.futa_suta, self.workers_comp,
                self.general_liability, self.benefits)

    @property
    def included(self) -> bool:
        return all(c.included for c in self.components)

    @property
    def multiplier(self) -> Decimal | None:
        if not self.included:
            return None
        return Decimal(1) + sum((c.value for c in self.components), Decimal(0))

    @classmethod
    def flat(cls, *, fica, futa_suta, workers_comp, general_liability,
             benefits, as_of: date) -> BurdenStack:
        """Build from plain strings. None yields an unresolved component."""

        def ref(name: str, raw) -> PriceRef:
            if raw is None:
                return PriceRef.unresolved(
                    unit="fraction", source="settings",
                    rule=f"{name} not configured",
                )
            return PriceRef(
                value=Decimal(str(raw)), unit="fraction", source="settings:burden",
                as_of=as_of, confidence="confirmed",
                rule=f"{name} configured as fraction of base wage",
            )

        return cls(
            fica=ref("fica", fica),
            futa_suta=ref("futa_suta", futa_suta),
            workers_comp=ref("workers_comp", workers_comp),
            general_liability=ref("general_liability", general_liability),
            benefits=ref("benefits", benefits),
        )


#: Default per-source staleness windows, longest-prefix matched against
#: PriceRef.source. OEWS publishes annually with about a ten-month lag, so a
#: current vintage can legitimately be ~23 months old; 730 days is the
#: smallest round window that never flags a current vintage. "default"
#: covers book prices and manual entries.
DEFAULT_STALENESS_WINDOWS: dict[str, int] = {
    "default": 90,
    "bls:oews": 730,
    "bls:ppi": 90,
}


def staleness_window_for(source: str, windows: dict[str, int]) -> int:
    """Resolve the staleness window for a source string.

    Longest matching non-default prefix wins; otherwise the "default" entry
    (falling back to 90 when the mapping omits it).
    """
    best_len = -1
    best_days = None
    for prefix, days in windows.items():
        if prefix != "default" and source.startswith(prefix) and len(prefix) > best_len:
            best_len = len(prefix)
            best_days = days
    if best_days is not None:
        return best_days
    return windows.get("default", 90)


class PriceContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    site_zip: str
    metro: str | None
    as_of: date
    staleness_windows: dict[str, int] = Field(
        default_factory=lambda: dict(DEFAULT_STALENESS_WINDOWS)
    )
