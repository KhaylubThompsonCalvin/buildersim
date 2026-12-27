"""Dashboard, operational price book, and operational settings (admin)."""
from __future__ import annotations

from flask import (
    Blueprint, abort, g, redirect, render_template, request, url_for,
)

from webapp.db import utcnow, local_date
from webapp.models import PriceBookEntry
from webapp.security import admin_required
from webapp.services import market_index
from webapp.services import pricebook as pb
from webapp.services import settings as settings_service

bp = Blueprint("pages", __name__)


@bp.get("/price-book/market-index")
@admin_required
def market_index_page():
    return render_template("market_index.html", s=market_index.status(g.db))


@bp.post("/price-book/market-index/import")
@admin_required
def market_index_import():
    """FRED CSV import for the market index. Like the supplier import: a
    database backup is taken FIRST, fail-closed."""
    from flask import current_app
    from webapp.services.jobs import backup_database
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return render_template("market_index.html", s=market_index.status(g.db),
                               error="Choose a CSV file to import."), 400
    try:
        text = upload.read(1024 * 1024).decode("utf-8-sig")
    except UnicodeDecodeError:
        return render_template("market_index.html", s=market_index.status(g.db),
                               error="The file must be UTF-8 CSV."), 400
    backup_database(current_app.config["DATABASE"], label="pre-index-import")
    try:
        import os as _os
        report = market_index.import_csv(
            g.db, text, series_id=market_index.DEFAULT_SERIES,
            source_url=market_index.SERIES[market_index.DEFAULT_SERIES]["home"],
            file_name=_os.path.basename(upload.filename or "")[:80],
            user=g.current_user)
    except market_index.MarketIndexError as exc:
        return render_template("market_index.html", s=market_index.status(g.db),
                               error=str(exc)), 400
    g.db.commit()
    return render_template("market_index.html", s=market_index.status(g.db),
                           import_report=report)


@bp.get("/")
def dashboard():
    if g.current_user is None:
        return render_template("landing.html")    # what this is, before the login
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

    # Action signals from REAL data only; each renders only when nonzero.
    from webapp.models import Message, ScheduleBlock
    today = local_date(utcnow())
    scheduled_today = (
        g.db.query(ScheduleBlock)
        .filter(ScheduleBlock.work_date == today,
                ScheduleBlock.status.in_(("planned", "started"))).count())
    # A customer thread awaits a reply when its NEWEST message was
    # written by the customer (author id equals the thread's user id).
    latest_by_user: dict[int, Message] = {}
    for message in g.db.query(Message).order_by(Message.id).all():
        latest_by_user[message.user_id] = message
    awaiting_reply = sum(
        1 for m in latest_by_user.values()
        if m.created_by_id is not None and m.created_by_id == m.user_id)
    windows = settings_service.get_group(g.db, "staleness_windows")
    stale_prices = sum(
        1 for e in g.db.query(PriceBookEntry).all()
        if pb.entry_status(e, today=today, windows=windows)["stale"])
    # The Today board's sections (field-ledger redesign): read-only, stored rows only.
    from webapp.services import office_view
    sections = office_view.today_sections(g.db, g.store, url_for, today)
    return render_template(
        "dashboard.html", jobs=jobs, needs_attention=needs_attention,
        missing=office_view.missing_words(open_gaps), recent=recent,
        scheduled_today=scheduled_today, awaiting_reply=awaiting_reply,
        stale_prices=stale_prices, sections=sections,
        today_label=office_view.day_label(today),
    )


# --- the Create menu (the + tab) ------------------------------------------------

# Create-menu actions that belong to one job: the menu first asks which job,
# then links to that job's existing page. Navigation only; no new behavior.
_CREATE_PICKS = {
    "text": ("Quote from a text", "jobs.draft_from_request"),
    "photos": ("Quote from photos", "jobs.draft_from_request"),
    "walk": ("Walk a unit and talk", "jobs.walk_unit"),
    "invoice": ("Invoice a finished unit", "jobs.invoice_new"),
}


@bp.get("/new")
@admin_required
def create_menu():
    from flask import current_app
    pick = request.args.get("for", "")
    if pick not in _CREATE_PICKS:
        pick = ""
    jobs = (sorted(g.store.all_jobs(), key=lambda j: j.priced_on, reverse=True)
            if pick else [])
    return render_template(
        "create.html", pick=pick, picks=_CREATE_PICKS, jobs=jobs,
        has_walk="jobs.walk_unit" in current_app.view_functions)


# --- price book (operational) ------------------------------------------------

def _book_context(q: str = "", flt: str = "", error: str | None = None,
                  form: dict | None = None):
    entries = g.db.query(PriceBookEntry).order_by(PriceBookEntry.sku).all()
    if q:
        needle = q.lower()
        entries = [e for e in entries
                   if needle in e.sku.lower() or needle in e.item.lower()
                   or needle in (e.supplier or "").lower()]
    windows = settings_service.get_group(g.db, "staleness_windows")
    today = local_date(utcnow())
    rows = [(e, pb.entry_status(e, today=today, windows=windows))
            for e in entries]
    if flt == "eligible":
        rows = [r for r in rows if r[1]["eligible"]]
    elif flt == "gaps":
        rows = [r for r in rows if not r[1]["eligible"]]
    elif flt == "stale":
        rows = [r for r in rows if r[1]["stale"]]
    return dict(rows=rows, q=q, flt=flt, error=error, form=form or {})


@bp.get("/price-book")
@admin_required
def price_book():
    return render_template("pricebook.html", **_book_context(
        q=(request.args.get("q") or "").strip(),
        flt=request.args.get("filter", "")))


@bp.post("/price-book/new")
@admin_required
def price_book_new():
    try:
        entry = pb.create_entry(
            g.db, sku=request.form.get("sku", ""),
            item=request.form.get("item", ""),
            unit=request.form.get("unit", ""),
            cost=request.form.get("cost", ""),
            supplier=request.form.get("supplier", ""),
            quoted_on=request.form.get("quoted_on", ""),
            confidence=request.form.get("confidence", "seed"),
            user=g.current_user)
    except pb.PriceBookError as exc:
        return render_template(
            "pricebook.html",
            **_book_context(error=str(exc), form=request.form)), 400
    return redirect(url_for("pages.price_book_entry", sku=entry.sku))


@bp.post("/price-book/import")
@admin_required
def price_book_import():
    """Supplier CSV import. A database backup is taken FIRST, fail-closed:
    no backup, no import."""
    from flask import current_app
    from webapp.services.jobs import backup_database
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return render_template(
            "pricebook.html",
            **_book_context(error="Choose a CSV file to import.")), 400
    try:
        text = upload.read(1024 * 1024).decode("utf-8-sig")
    except UnicodeDecodeError:
        return render_template(
            "pricebook.html",
            **_book_context(error="The file must be UTF-8 CSV.")), 400
    backup_database(current_app.config["DATABASE"], label="pre-import")
    try:
        import os as _os
        safe_name = _os.path.basename(upload.filename or "")[:80]
        report = pb.import_csv(g.db, text, user=g.current_user,
                               source_name=safe_name)
    except pb.PriceBookError as exc:
        return render_template(
            "pricebook.html", **_book_context(error=str(exc))), 400
    context = _book_context()
    context["import_report"] = report
    return render_template("pricebook.html", **context)


@bp.get("/price-book/<sku>")
@admin_required
def price_book_entry(sku: str):
    entry = g.db.query(PriceBookEntry).filter_by(sku=sku).one_or_none()
    if entry is None:
        abort(404)
    windows = settings_service.get_group(g.db, "staleness_windows")
    status = pb.entry_status(entry, today=local_date(utcnow()), windows=windows)
    history = pb.history_for(g.db, sku)
    return render_template("pricebook_entry.html", e=entry, status=status,
                           history=history,
                           error=request.args.get("error"))


@bp.post("/price-book/<sku>/update")
@admin_required
def price_book_update(sku: str):
    try:
        pb.update_entry(
            g.db, sku,
            item=request.form.get("item", ""),
            unit=request.form.get("unit", ""),
            cost=request.form.get("cost", ""),
            supplier=request.form.get("supplier", ""),
            quoted_on=request.form.get("quoted_on", ""),
            confidence=request.form.get("confidence", "seed"),
            note=request.form.get("note", ""),
            user=g.current_user)
    except pb.PriceBookError as exc:
        return redirect(url_for("pages.price_book_entry", sku=sku,
                                error=str(exc)))
    return redirect(url_for("pages.price_book_entry", sku=sku))


@bp.post("/price-book/<sku>/deactivate")
@admin_required
def price_book_deactivate(sku: str):
    try:
        pb.set_active(g.db, sku, False, user=g.current_user,
                      note=request.form.get("note", ""))
    except pb.PriceBookError:
        abort(404)
    return redirect(url_for("pages.price_book_entry", sku=sku))


@bp.post("/price-book/<sku>/reactivate")
@admin_required
def price_book_reactivate(sku: str):
    try:
        pb.set_active(g.db, sku, True, user=g.current_user,
                      note=request.form.get("note", ""))
    except pb.PriceBookError:
        abort(404)
    return redirect(url_for("pages.price_book_entry", sku=sku))


# --- settings (operational) --------------------------------------------------

def _settings_context(error: str | None = None, saved: str | None = None):
    return dict(
        business=settings_service.get_group(g.db, "business"),
        estimating=settings_service.get_group(g.db, "estimating_defaults"),
        burden=settings_service.get_group(g.db, "burden_defaults"),
        windows=settings_service.get_group(g.db, "staleness_windows"),
        labor_rates=__import__("webapp.services.labor_rates", fromlist=["get_rates"]).get_rates(g.db),
        trades=__import__("webapp.services.labor_rates", fromlist=["TRADES"]).TRADES,
        error=error, saved=saved,
    )


@bp.get("/settings")
@admin_required
def settings():
    return render_template("settings.html", **_settings_context(
        saved=request.args.get("saved")))


def _save(group: str, saver):
    try:
        saver()
    except settings_service.SettingsError as exc:
        return render_template("settings.html",
                               **_settings_context(error=str(exc))), 400
    return redirect(url_for("pages.settings", saved=group))


@bp.post("/settings/business")
@admin_required
def settings_business():
    return _save("business", lambda: settings_service.save_business(
        g.db, name=request.form.get("name", ""),
        proposal_terms=request.form.get("proposal_terms", ""),
        payment_instructions=request.form.get("payment_instructions", ""),
        **{k: request.form.get(k, "") for k in settings_service.PAY_FIELDS}))


@bp.post("/settings/estimating")
@admin_required
def settings_estimating():
    return _save("estimating", lambda:
                 settings_service.save_estimating_defaults(g.db, request.form))


@bp.post("/settings/burden")
@admin_required
def settings_burden():
    return _save("burden", lambda:
                 settings_service.save_burden_defaults(g.db, request.form))


@bp.post("/settings/labor-rates")
@admin_required
def settings_labor_rates():
    from webapp.services import labor_rates
    try:
        labor_rates.save_rates(g.db, request.form)
    except labor_rates.LaborRateError as exc:
        return render_template("settings.html",
                               **_settings_context(error=str(exc))), 400
    return redirect(url_for("pages.settings", saved="labor-rates") + "#labor-rates")


@bp.post("/settings/staleness")
@admin_required
def settings_staleness():
    return _save("staleness", lambda:
                 settings_service.save_staleness_windows(g.db, request.form))
