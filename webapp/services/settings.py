"""Persistent application settings over the app_settings key-value table.

Groups (each one JSON value under a stable key):
- business: display identity used on proposals
- estimating_defaults: applied to NEW jobs at creation (existing jobs keep
  their own job_settings; sealed revisions are frozen regardless)
- burden_defaults: labor burden fractions for new jobs
- staleness_windows: per-source staleness policy for new jobs

Rules:
- every estimate-affecting value is explicit and validated; nothing ever
  silently receives an industry default. Blank overhead is stored as an
  explicit None and honestly produces COST ONLY estimates.
- validation reuses the engine's own bounds (margin ceiling, non-negative
  percentages) by constructing an engine JobSettings.
"""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

from engine.models.job import JobSettings as EngineJobSettings

from webapp.models import AppSetting

SEED_DEFAULTS: dict[str, dict] = {
    "business": {
        "name": "Manors Bid",
        "proposal_terms": "Proposal valid 30 days. Work scheduled on acceptance.",
    },
    "estimating_defaults": {
        "overhead_method": "per_labor_hour",
        "annual_overhead": "60000",
        "annual_billable_hours": "1500",
        "overhead_pct": None,
        "contingency_pct": "0.05",
        "target_margin_pct": "0.25",
        "material_tax_rate": "0",
        "labor_taxable": False,
    },
    "burden_defaults": {
        "fica": "0.0765", "futa_suta": "0.019", "workers_comp": "0.12",
        "general_liability": "0.024", "benefits": "0.05",
    },
    "staleness_windows": {"default": 90, "bls:oews": 730, "bls:ppi": 90},
    "labor_rates": {},       # the contractor's own base wages by SOC; none until entered
}


class SettingsError(Exception):
    pass


def get_group(db, group: str) -> dict:
    row = db.get(AppSetting, group)
    if row is None:
        value = SEED_DEFAULTS[group]
        db.add(AppSetting(key=group, value_json=json.dumps(value)))
        db.flush()
        return dict(value)
    return json.loads(row.value_json)


def _put_group(db, group: str, value: dict) -> None:
    row = db.get(AppSetting, group)
    if row is None:
        db.add(AppSetting(key=group, value_json=json.dumps(value)))
    else:
        row.value_json = json.dumps(value)
    db.flush()


def _dec_or_none(raw, name: str, allow_blank: bool) -> str | None:
    if raw is None or str(raw).strip() == "":
        if allow_blank:
            return None
        raise SettingsError(f"{name} requires an explicit value.")
    try:
        return str(Decimal(str(raw).strip()))
    except InvalidOperation:
        raise SettingsError(f"{name} must be a decimal number.") from None


PAY_FIELDS = ("pay_check", "pay_zelle", "pay_app", "pay_link")  # ways to pay, each optional (2026-10-15)


def save_business(db, *, name: str, proposal_terms: str, payment_instructions: str = "", **ways) -> dict:
    if not name.strip():
        raise SettingsError("Business name is required.")
    if not proposal_terms.strip():
        raise SettingsError("Proposal terms are required.")
    value = {"name": name.strip(), "proposal_terms": proposal_terms.strip(),
             "payment_instructions": payment_instructions.strip()[:500],
             **{k: (ways.get(k) or "").strip()[:140] for k in PAY_FIELDS}}
    _put_group(db, "business", value)
    return value


def save_estimating_defaults(db, form: dict) -> dict:
    method = form.get("overhead_method", "per_labor_hour")
    value = {
        "overhead_method": method,
        "annual_overhead": _dec_or_none(
            form.get("annual_overhead"), "Annual overhead", allow_blank=True),
        "annual_billable_hours": _dec_or_none(
            form.get("annual_billable_hours"), "Annual billable hours",
            allow_blank=True),
        "overhead_pct": _dec_or_none(
            form.get("overhead_pct"), "Overhead percent", allow_blank=True),
        "contingency_pct": _dec_or_none(
            form.get("contingency_pct"), "Contingency", allow_blank=False),
        "target_margin_pct": _dec_or_none(
            form.get("target_margin_pct"), "Target margin", allow_blank=False),
        "material_tax_rate": _dec_or_none(
            form.get("material_tax_rate"), "Material tax rate",
            allow_blank=False),
        "labor_taxable": form.get("labor_taxable") in (True, "true", "on", "1"),
    }
    # The engine's own validation is the authority (margin ceiling, bounds).
    try:
        EngineJobSettings(
            overhead_method=value["overhead_method"],
            annual_overhead=value["annual_overhead"],
            annual_billable_hours=value["annual_billable_hours"],
            overhead_pct=value["overhead_pct"],
            contingency_pct=value["contingency_pct"],
            target_margin_pct=value["target_margin_pct"],
            material_tax_rate=value["material_tax_rate"],
            labor_taxable=value["labor_taxable"],
        )
    except Exception as exc:
        errors = getattr(exc, "errors", None)
        if callable(errors):
            message = "; ".join(
                e.get("msg", "").removeprefix("Value error, ")
                for e in errors())
        else:
            message = str(exc)
        raise SettingsError(message[:300]) from None
    _put_group(db, "estimating_defaults", value)
    return value


def save_burden_defaults(db, form: dict) -> dict:
    value = {}
    for name in ("fica", "futa_suta", "workers_comp",
                 "general_liability", "benefits"):
        raw = _dec_or_none(form.get(name), name, allow_blank=False)
        fraction = Decimal(raw)
        if not (Decimal(0) <= fraction < Decimal(1)):
            raise SettingsError(
                f"{name} must be a fraction of base wage between 0 and 1.")
        value[name] = raw
    _put_group(db, "burden_defaults", value)
    return value


def save_staleness_windows(db, form: dict) -> dict:
    """form: {'default': '90', 'bls:oews': '730', ...} plus optional new
    prefix/days pair."""
    value: dict[str, int] = {}
    current = get_group(db, "staleness_windows")
    for prefix in current:
        raw = str(form.get(prefix, "")).strip()
        if not raw:
            raise SettingsError(f"Window for '{prefix}' requires a value.")
        try:
            days = int(raw)
        except ValueError:
            raise SettingsError(
                f"Window for '{prefix}' must be whole days.") from None
        if days <= 0:
            raise SettingsError(f"Window for '{prefix}' must be positive.")
        value[prefix] = days
    new_prefix = str(form.get("new_prefix", "")).strip()
    if new_prefix:
        try:
            days = int(str(form.get("new_days", "")).strip())
        except ValueError:
            raise SettingsError("New window needs whole days.") from None
        if days <= 0:
            raise SettingsError("New window must be positive.")
        value[new_prefix] = days
    if "default" not in value:
        raise SettingsError("The 'default' window is required.")
    _put_group(db, "staleness_windows", value)
    return value


def new_job_settings(db) -> tuple[dict, dict]:
    """(settings dict for job creation, burden dict). Explicit values only."""
    defaults = get_group(db, "estimating_defaults")
    windows = get_group(db, "staleness_windows")
    burden = get_group(db, "burden_defaults")
    settings = dict(defaults)
    settings["staleness_windows"] = windows
    return settings, burden
