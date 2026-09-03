"""Admin Price Intelligence: candidate observations beside the active
book, honest comparison, and explicit acceptance. Admin-only: this is
internal contractor intelligence and never reaches the portal."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint, abort, g, redirect, render_template, request, url_for,
)
from sqlalchemy import func

from webapp.db import utcnow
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
        unlinked=unlinked, providers=provider_panel(), q=query,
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
    today = utcnow().date()
    comparison = price_intel.compare(entry, observations, today=today,
                                     quantity=quantity)
    status = pricebook.entry_status(entry, today=today, windows=_windows())
    return render_template(
        "price_intel/detail.html", entry=entry, status=status,
        comparison=comparison, quantity=quantity_raw,
        quantity_error=quantity_error)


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
