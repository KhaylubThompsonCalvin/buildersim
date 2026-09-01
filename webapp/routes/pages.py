"""Dashboard, price book, and settings surfaces (admin only)."""
from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, url_for

from webapp.security import admin_required
from webapp.services.jobs import DEFAULT_BURDEN, DEFAULT_SETTINGS

bp = Blueprint("pages", __name__)


@bp.get("/")
def dashboard():
    if g.current_user is None:
        return redirect(url_for("auth.login"))
    if g.current_user.role != "admin":
        return redirect(url_for("portal.home"))
    jobs = g.store.all_jobs()
    needs_attention = [
        j for j in jobs
        if j.rollup.cost_only or any(
            gap.kind in ("unresolved", "seed", "setting") for gap in j.report.gaps
        )
    ]
    open_gaps = sum(
        1 for j in jobs for gap in j.report.gaps
        if gap.kind in ("unresolved", "seed", "setting")
    )
    recent = sorted(jobs, key=lambda j: j.priced_on, reverse=True)[:5]
    return render_template(
        "dashboard.html", jobs=jobs, needs_attention=needs_attention,
        open_gaps=open_gaps, recent=recent,
    )


@bp.get("/price-book")
@admin_required
def price_book():
    return render_template("pricebook.html", rows=g.store.price_book_rows())


@bp.get("/settings")
@admin_required
def settings():
    return render_template(
        "settings.html", settings=DEFAULT_SETTINGS, burden=DEFAULT_BURDEN,
    )
