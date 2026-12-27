"""Admin Price Intelligence: candidate observations beside the active
book, honest comparison, and explicit acceptance. Admin-only: this is
internal contractor intelligence and never reaches the portal."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint, abort, current_app, g, redirect, render_template, request, url_for,
)
from sqlalchemy import func

from webapp.db import utcnow, local_date
from webapp.models import MaterialPriceObservation, PriceBookEntry
from webapp.security import admin_required
from webapp.services import price_intel
from webapp.services import pricebook
from webapp.services.price_providers import provider_panel
from webapp.services.settings import get_group

bp = Blueprint("price_intel", __name__, url_prefix="/price-intelligence")


def _windows() -> dict:
    return get_group(g.db, "staleness_windows")


@bp.get("/")
@admin_required
def index():
    query = (request.args.get("q") or "").strip()
    zip_code = (request.args.get("zip") or "").strip()
    entries = g.db.query(PriceBookEntry).order_by(PriceBookEntry.sku)
    if query:
        like = f"%{query}%"
        entries = entries.filter(
            PriceBookEntry.sku.ilike(like) | PriceBookEntry.item.ilike(like))
    entries = entries.all()
    counts = dict(
        g.db.query(MaterialPriceObservation.sku,
                   func.count(MaterialPriceObservation.id))
        .filter(MaterialPriceObservation.sku.isnot(None))
        .group_by(MaterialPriceObservation.sku).all())
    unlinked_rows = (g.db.query(MaterialPriceObservation)
                     .filter(MaterialPriceObservation.sku.is_(None))
                     .order_by(MaterialPriceObservation.id.desc())
                     .limit(20).all())
    unlinked = [{"observation": row,
                 "suggestions": price_intel.suggest_matches(g.db, row)}
                for row in unlinked_rows]
    return render_template(
        "price_intel/index.html", entries=entries, counts=counts,
        unlinked=unlinked, providers=provider_panel(production=current_app.config["PRODUCTION"]), q=query,
        zip_code=zip_code)


@bp.get("/<sku>")
@admin_required
def detail(sku: str):
    entry = g.db.query(PriceBookEntry).filter_by(
        sku=sku.upper()).one_or_none()
    if entry is None:
        abort(404)
    observations = (g.db.query(MaterialPriceObservation)
                    .filter_by(sku=entry.sku)
                    .order_by(MaterialPriceObservation.observed_at.desc())
                    .all())
    quantity = None
    quantity_raw = (request.args.get("qty") or "").strip()
    quantity_error = None
    if quantity_raw:
        try:
            quantity = Decimal(quantity_raw)
            if quantity <= 0:
                raise InvalidOperation
        except InvalidOperation:
            quantity, quantity_error = None, "Quantity must be a positive number."
    today = local_date(utcnow())
    comparison = price_intel.compare(entry, observations, today=today,
                                     quantity=quantity)
    status = pricebook.entry_status(entry, today=today, windows=_windows())
    return render_template(
        "price_intel/detail.html", entry=entry, status=status,
        comparison=comparison, quantity=quantity_raw,
        quantity_error=quantity_error)


VALIDATABLE_PROVIDERS = ("onebuild", "lowes")


def _validate_context(message=None, results=None, warnings=None,
                      errors=None):
    from flask import current_app
    from webapp.services.price_providers import all_providers
    from webapp.services.provider_ingest import provider_health
    return dict(
        health=provider_health(g.db, [p.info for p in all_providers()]),
        playback_available=(current_app.config.get("DEMO_MODE")
                            and not current_app.config.get("PRODUCTION")),
        message=message, results=results or [],
        warnings=warnings or [], errors=errors or [])


def _validation_or_404() -> None:
    """External price provider validation is a development tool: no live
    adapter exists yet, so a real workspace does not show it."""
    if current_app.config.get("PRODUCTION"):
        abort(404)


@bp.get("/providers/validate")
@admin_required
def validate_page():
    _validation_or_404()
    return render_template("price_intel/validate.html",
                           **_validate_context())


@bp.post("/providers/validate")
@admin_required
def validate_run():
    """Live provider validation. Without credentials every external
    provider refuses honestly; nothing fake ever renders here."""
    from webapp.services.price_providers import (
        LowesProvider, OneBuildProvider, ProviderNotConfigured,
    )
    from webapp.services.provider_ingest import record_provider_event
    _validation_or_404()
    provider_id = request.form.get("provider", "")
    if provider_id not in VALIDATABLE_PROVIDERS:
        abort(400, description="Unknown provider.")
    query = (request.form.get("query") or "").strip()[:120]
    zip_code = (request.form.get("zip") or "").strip()[:10]
    provider = (OneBuildProvider() if provider_id == "onebuild"
                else LowesProvider())
    try:
        provider.search(query, zip_code or None)
    except ProviderNotConfigured as exc:
        record_provider_event(g.db, provider=provider_id, kind="failure",
                              category="not_configured", detail=str(exc))
        return render_template(
            "price_intel/validate.html", **_validate_context(
                message=f"{provider.info.label} is not configured. "
                        f"Connect credentials before live validation "
                        f"(see docs/owner/1build-onboarding.md). No live "
                        f"request was made and nothing was recorded as a "
                        f"price."))
    # Unreachable until a live adapter ships behind credentials.
    abort(501)


@bp.post("/providers/validate/playback")
@admin_required
def validate_playback():
    """SYNTHETIC FIXTURE PLAYBACK: development/testing mode only.
    Exercises the real parse/normalize pipeline on bundled synthetic
    data; every resulting observation is labeled synthetic and never
    mistakable for a real provider price."""
    import json
    import pathlib
    from flask import current_app
    from webapp.services.provider_ingest import (
        ingest_parsed_items, parse_onebuild_response,
        record_provider_event,
    )
    if current_app.config.get("PRODUCTION") \
            or not current_app.config.get("DEMO_MODE"):
        abort(404)
    fixture = (pathlib.Path(current_app.root_path).parent / "tests"
               / "fixtures" / "onebuild" / "sample_response.json")
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    parsed, errors = parse_onebuild_response(payload)
    observations, warnings = ingest_parsed_items(
        g.db, parsed, provider="onebuild-synthetic", user=g.current_user)
    record_provider_event(
        g.db, provider="onebuild-synthetic", kind="success",
        category="fixture_playback",
        detail=f"{len(observations)} synthetic candidates ingested, "
               f"{len(errors)} items rejected with named reasons")
    return render_template(
        "price_intel/validate.html", **_validate_context(
            message=f"Synthetic playback complete: {len(observations)} "
                    f"candidate(s) ingested as onebuild-synthetic "
                    f"(DEVELOPMENT ONLY, not real prices).",
            results=observations, warnings=warnings, errors=errors))


@bp.post("/observations")
@admin_required
def record():
    form = request.form
    try:
        observation = price_intel.record_observation(
            g.db, item=form.get("item", ""),
            unit_price=form.get("unit_price", ""), uom=form.get("uom", ""),
            provider="manual", sku=form.get("sku", ""),
            location_zip=form.get("location_zip", ""),
            availability=form.get("availability", ""),
            delivery_cost=form.get("delivery_cost", ""),
            fees=form.get("fees", ""), source_url=form.get("source_url", ""),
            confidence=form.get("confidence", "confirmed"),
            brand=form.get("brand", ""),
            model_number=form.get("model_number", ""),
            upc=form.get("upc", ""),
            pack_quantity=form.get("pack_quantity", ""),
            note=form.get("note", ""), user=g.current_user)
    except price_intel.PriceIntelError as exc:
        abort(400, description=str(exc))
    if observation.sku:
        return redirect(url_for("price_intel.detail", sku=observation.sku))
    return redirect(url_for("price_intel.index"))


@bp.post("/observations/<public_id>/link")
@admin_required
def link(public_id: str):
    """The explicit human confirmation of product identity. Matching
    only ever SUGGESTS; this click is what makes prices comparable."""
    observation = (g.db.query(MaterialPriceObservation)
                   .filter_by(public_id=public_id).one_or_none())
    if observation is None:
        abort(404)
    try:
        price_intel.link_observation(
            g.db, observation=observation,
            sku=request.form.get("sku", ""))
    except price_intel.PriceIntelError as exc:
        abort(400, description=str(exc))
    return redirect(url_for("price_intel.detail", sku=observation.sku))


@bp.post("/observations/<public_id>/accept")
@admin_required
def accept(public_id: str):
    observation = (g.db.query(MaterialPriceObservation)
                   .filter_by(public_id=public_id).one_or_none())
    if observation is None:
        abort(404)
    try:
        entry = price_intel.accept_observation(
            g.db, observation=observation, user=g.current_user)
    except (price_intel.PriceIntelError, pricebook.PriceBookError) as exc:
        abort(400, description=str(exc))
    return redirect(url_for("price_intel.detail", sku=entry.sku))
