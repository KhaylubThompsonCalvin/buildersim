"""Turn user measurements into material and labor quantities."""
from __future__ import annotations

import math
from decimal import ROUND_CEILING, Decimal

from pydantic import BaseModel, ConfigDict

from engine.expr import ExpressionError, compile_expr
from engine.models.assembly import Assembly, InputSpec, Rounding

QUARTER = Decimal("0.25")


class TakeoffError(ValueError):
    """Raised when supplied inputs do not satisfy the assembly's contract."""


class MaterialQty(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    qty_net: Decimal
    qty_with_waste: Decimal
    waste_pct: Decimal
    rounding: Rounding
    rate: bool = False


class LaborQty(BaseModel):
    model_config = ConfigDict(frozen=True)

    trade: str
    soc: str
    quantity: Decimal
    productivity_hr_per: Decimal
    hours: Decimal


class TakeoffResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    materials: list[MaterialQty]
    labor: list[LaborQty]


def _coerce(spec: InputSpec, raw) -> Decimal | str:
    if spec.type == "choice" and any(isinstance(c, str) for c in (spec.choices or [])):
        text = str(raw).strip()                    # a text choice fills material codes only
        if text not in [str(c) for c in spec.choices]:
            raise TakeoffError(f"input {spec.key!r} must be one of {list(spec.choices)}, got {raw!r}")
        return text
    try:
        value = Decimal(str(raw))
    except Exception as exc:
        raise TakeoffError(f"input {spec.key!r} must be numeric, got {raw!r}") from exc
    if spec.min is not None and value < spec.min:
        raise TakeoffError(f"input {spec.key!r} is below min {spec.min}, got {value}")
    if spec.type == "choice":
        allowed = [Decimal(str(c)) for c in (spec.choices or [])]
        if value not in allowed:
            raise TakeoffError(f"input {spec.key!r} must be one of {allowed}, got {value}")
    return value


def _resolve_inputs(assembly: Assembly, inputs: dict) -> dict[str, Decimal | str]:
    resolved: dict[str, Decimal | str] = {}
    for spec in assembly.inputs:
        if spec.key in inputs and inputs[spec.key] is not None:
            resolved[spec.key] = _coerce(spec, inputs[spec.key])
        elif spec.default is not None:
            resolved[spec.key] = _coerce(spec, spec.default)
        else:
            raise TakeoffError(f"input {spec.key!r} is required and has no default")
    return resolved


def _apply_rounding(qty: Decimal, rounding: Rounding) -> Decimal:
    if rounding == "up":
        return Decimal(math.ceil(qty))
    if rounding == "quarter":
        return (qty / QUARTER).quantize(Decimal(1), rounding=ROUND_CEILING) * QUARTER
    return qty


def takeoff(
    assembly: Assembly,
    inputs: dict,
    waste_pct_override: Decimal | None = None,
) -> TakeoffResult:
    values = _resolve_inputs(assembly, inputs)
    texts = {k: v for k, v in values.items() if isinstance(v, str)}
    values = {k: v for k, v in values.items() if not isinstance(v, str)}
    keys = assembly.input_keys - set(texts)

    materials: list[MaterialQty] = []
    for spec in assembly.materials:
        try:
            qty_net = compile_expr(spec.qty, keys).evaluate(values)
        except ExpressionError as exc:
            raise TakeoffError(f"material {spec.sku}: {exc}") from exc
        waste = spec.waste_pct if waste_pct_override is None else waste_pct_override
        gross = qty_net * (Decimal(1) + waste / Decimal(100))
        materials.append(
            MaterialQty(
                sku=spec.sku.format(**{k: v.upper() for k, v in texts.items()}) if texts else spec.sku,
                qty_net=qty_net,
                qty_with_waste=_apply_rounding(gross, spec.rounding),
                waste_pct=waste,
                rounding=spec.rounding,
                rate=assembly.pricing == "rate",
            )
        )

    labor: list[LaborQty] = []
    for spec in assembly.labor:
        try:
            quantity = compile_expr(spec.quantity, keys).evaluate(values)
        except ExpressionError as exc:
            raise TakeoffError(f"labor {spec.trade}: {exc}") from exc
        labor.append(
            LaborQty(
                trade=spec.trade,
                soc=spec.soc,
                quantity=quantity,
                productivity_hr_per=spec.productivity_hr_per,
                hours=quantity * spec.productivity_hr_per,
            )
        )

    return TakeoffResult(materials=materials, labor=labor)
