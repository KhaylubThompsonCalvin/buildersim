"""Dashboard, price book, and settings surfaces."""
from __future__ import annotations

from flask import Blueprint, current_app, render_template

from webapp.demo import DemoStore

bp = Blueprint("pages", __name__)


def _store() -> DemoStore:
    return current_app.extensions["demo_store"]


@bp.get("/")
def dashboard():
    store = _store()
    jobs = list(store.jobs.values())
    needs_attention = [
        j for j in jobs
        if j.rollup.cost_only or any(
            g.kind in ("unresolved", "seed", "setting") for g in j.report.gaps
        )
    ]
    open_gaps = sum(
        1 for j in jobs for g in j.report.gaps
        if g.kind in ("unresolved", "seed", "setting")
    )
    recent = sorted(jobs, key=lambda j: j.priced_on, reverse=True)[:5]
    return render_template(
        "dashboard.html", jobs=jobs, needs_attention=needs_attention,
        open_gaps=open_gaps, recent=recent,
    )


@bp.get("/price-book")
def price_book():
    store = _store()
    rows = store.price_book_rows()
    return render_template("pricebook.html", rows=rows)


@bp.get("/settings")
def settings():
    from webapp.demo import DEMO_BURDEN, DEMO_SETTINGS
    return render_template(
        "settings.html", settings=DEMO_SETTINGS, burden=DEMO_BURDEN,
    )
