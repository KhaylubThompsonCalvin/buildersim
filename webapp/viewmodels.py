"""View models for the frontend.

Two contracts live here:

1. ``MeasurementRef`` - the frontend contract for measurement provenance.
   It is the conceptual twin of the engine's ``PriceRef``: a physical
   dimension is never just a number, it is a number plus where it came from,
   how it was captured, when, with what confidence, and whether a human has
   verified it. This is a FRONTEND contract only - the durable domain model
   is designed later, around the UX this contract shapes.

2. ``client_proposal`` - the allowlist serializer for the client-facing
   proposal. It builds its output field by explicit field and never receives
   or passes through engine objects, so internal economics cannot leak into a
   client document via a shared template context. Enforced by
   tests/test_webapp.py, not by template discipline.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

# --- Measurement provenance (frontend contract) -----------------------------

MeasurementMethod = Literal[
    "manual",
    "laser",
    "lidar_roomplan",
    "arcore_depth",
    "rgb_metric_depth",
    "imported_plan",
    "photo_marker_plane",
    "photo_reference_taps",
]

MeasurementConfidence = Literal["high", "medium", "low"]

VerificationStatus = Literal["unverified", "confirmed", "corrected"]

METHOD_LABELS: dict[str, str] = {
    "manual": "Entered by hand",
    "laser": "Laser measure",
    "lidar_roomplan": "LiDAR / RoomPlan",
    "arcore_depth": "ARCore depth",
    "rgb_metric_depth": "Camera estimate",
    "imported_plan": "Imported plan",
    "photo_marker_plane": "Photo with the printed reference board",
    "photo_reference_taps": "Photo with tapped reference corners",
}

#: Methods whose raw output may be treated as trusted once confidence is high.
#: Camera-only estimates are NEVER trusted without human confirmation,
#: regardless of reported confidence.
METHODS_REQUIRING_CONFIRMATION = frozenset({
    "rgb_metric_depth", "arcore_depth", "photo_marker_plane", "photo_reference_taps"})


class MeasurementRef(BaseModel):
    """A measured dimension that carries its provenance.

    ``usable`` mirrors PriceRef.included: only a measurement a human has
    confirmed or corrected may feed estimating inputs. An unverified
    low-confidence camera guess is a gap with a name, not an input.
    """

    model_config = ConfigDict(frozen=True)

    key: str                       # "wall_a.length"
    label: str                     # "Wall A - length"
    value: Decimal
    unit: str                      # "ft", "in", "sf"
    source: str                    # "sim:roomplan:demo-device" / "manual:web-form"
    method: MeasurementMethod
    captured_at: datetime
    confidence: MeasurementConfidence
    verification_status: VerificationStatus

    @property
    def usable(self) -> bool:
        """May this value feed estimating inputs?"""
        return self.verification_status in ("confirmed", "corrected")

    @property
    def needs_attention(self) -> bool:
        return self.confidence == "low" and self.verification_status == "unverified"

    @property
    def method_label(self) -> str:
        return METHOD_LABELS.get(self.method, self.method)


# --- Client proposal (allowlist serializer) ----------------------------------

#: Key substrings that must never appear anywhere in serialized proposal
#: output. The webapp test walks the structure recursively against these.
FORBIDDEN_PROPOSAL_KEY_SUBSTRINGS = (
    "cost",
    "direct",
    "burden",
    "wage",
    "rate",
    "overhead",
    "margin",
    "markup",
    "break_even",
    "contingency",
    "hours",
    "confidence",
    "source",
    "comp",
)


class ProposalLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    description: str
    quantity: str          # display string, physical units only ("180 sf")
    amount: str = ""       # "$725.00" for a rate-card item (its own selling price); blank for estimated work


class ClientProposal(BaseModel):
    """Everything a client may see, and nothing else.

    Built by explicit copy in ``client_proposal``. Adding a field here means
    updating the allowlist test on purpose.
    """

    model_config = ConfigDict(frozen=True)

    business_name: str
    client: str
    site: str
    proposal_date: str
    proposal_number: str
    scope: tuple[ProposalLine, ...]
    exclusions: tuple[str, ...]    # gap lines reworded for a client
    price: str                     # formatted; single figure
    tax: str
    total: str
    terms: str


class ProposalBlocked(Exception):
    """Raised when a revision cannot honestly be proposed to a client."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__("; ".join(reasons))


def _fmt_money(value: Decimal) -> str:
    return f"${value:,.2f}"


#: Customer words for rate-card choices (design review, 2026-10-15).
CHOICE_WORDS: dict[str, str] = {
    "studio": "Studio", "1x1": "1 bed 1 bath", "2x1": "2 bed 1 bath", "2x2": "2 bed 2 bath",
    "3x2": "3 bed 2 bath", "spiff-only": "spiff only",
    "walls": "walls only", "walls-trim": "walls and trim", "walls-trim-ceiling": "walls, trim, and ceiling",
}


def _count_words(label: str, n) -> str:
    """'Doors repainted', 3 -> '3 doors repainted'; one of a thing reads singular."""
    words = label.split(" (")[0].removeprefix("Number of ").removesuffix(" of this type").split()
    if n == 1:
        for i, w in enumerate(words[:2]):
            if w.endswith("s") and not w.endswith("ss"):
                words[i] = w[:-1]
                break
    text = " ".join(words)
    return f"{n} {text[:1].lower()}{text[1:]}"


def rate_details(assembly, item) -> str:
    """A rate-card item in customer words: '2 bed 1 bath, walls and trim, 1 unit'. Zero counts are left out."""
    parts = []
    for spec in assembly.inputs:
        raw = item.inputs.get(spec.key)
        if raw is None:
            continue
        if spec.type == "choice":
            parts.append(CHOICE_WORDS.get(str(raw), str(raw)))
            continue
        try:
            n = Decimal(str(raw)).normalize()
        except ArithmeticError:
            continue
        if n == 0:
            continue
        parts.append(_count_words(spec.label, int(n) if n == n.to_integral_value() else n))
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def short_pack_name(name: str) -> str:
    """'Apartment painting (rate card: unit type and package)' -> 'Apartment painting'."""
    return name.split(" (rate card")[0]


def client_proposal(demo_job, store, business_name: str, terms: str) -> ClientProposal:
    """Build the client proposal by allowlist from a priced demo job.

    Refuses (ProposalBlocked) when the job is cost-only or has no price - a cost-only figure handed to a client is an invented price.
    """
    from webapp.services.invoices import rate_amount
    from webapp.services.jobs import scope_quantity

    r = demo_job.rollup
    if r.cost_only or r.price is None or r.total is None or r.tax is None:
        reasons = [r.cost_only_reason or "job has no computed price"]
        raise ProposalBlocked(reasons)

    scope = []
    exclusions = []
    for item in demo_job.job.work_items:
        if not item.valid:
            exclusions.append(f"{item.name}: to be scoped separately")
            continue
        assembly = store.assembly(item.assembly_id)
        if assembly is not None and getattr(assembly, "pricing", "cost") == "rate":
            amount = rate_amount(item)
            scope.append(ProposalLine(
                name=item.name,
                description=short_pack_name(assembly.name),
                quantity=rate_details(assembly, item),
                amount=_fmt_money(amount) if amount is not None else "",
            ))
        else:
            scope.append(ProposalLine(
                name=item.name,
                description=assembly.name if assembly else item.assembly_id,
                quantity=scope_quantity(store, item),
            ))
        for line in item.material_lines:
            if line.extended is None:
                exclusions.append(
                    f"{item.name}: {line.description} priced separately"
                )
        for line in item.labor_lines:
            if line.extended is None:
                exclusions.append(
                    f"{item.name}: {line.trade} work priced separately"
                )

    return ClientProposal(
        business_name=business_name,
        client=demo_job.job.client or "Client",
        site=f"ZIP {demo_job.job.site_zip}",
        proposal_date=demo_job.priced_on.isoformat(),
        proposal_number=f"{demo_job.slug.upper()}-R{demo_job.revision_number}",
        scope=tuple(scope),
        exclusions=tuple(dict.fromkeys(exclusions)),
        price=_fmt_money(r.price),
        tax=_fmt_money(r.tax),
        total=_fmt_money(r.total),
        terms=terms,
    )
