"""Operational price book and settings: validation, history lineage,
historical-revision protection, authorization, and persistence."""
from __future__ import annotations

from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.models import PriceBookEntry, PriceBookHistory
from webapp.services import pricebook as pb
from webapp.services import settings as settings_service
from webapp.services.jobs import DbStore


def _db(app):
    return app.extensions["session_factory"]()


def _store(app):
    return DbStore(_db(app), app.extensions["packs"],
                   app.extensions["crosswalk"])


# --- price book service ------------------------------------------------------

def test_create_confirmed_price_requires_cost_and_date(app):
    db = _db(app)
    with pytest.raises(pb.PriceBookError, match="never"):
        pb.create_entry(db, sku="NEW-1", item="Thing", unit="ea",
                        cost="", quoted_on="", confidence="confirmed")
    entry = pb.create_entry(db, sku="NEW-1", item="Thing", unit="ea",
                            cost="12.34", quoted_on="2026-08-30",
                            supplier="TestCo", confidence="confirmed")
    assert entry.cost == "12.34"
    db.rollback()
    db.close()


def test_seed_placeholder_allowed_without_numbers(app):
    db = _db(app)
    entry = pb.create_entry(db, sku="SEED-1", item="Placeholder", unit="ea",
                            confidence="seed")
    assert entry.cost is None
    assert entry.confidence == "seed"
    db.rollback()
    db.close()


def test_cost_validation_rejects_junk_and_negative(app):
    db = _db(app)
    for bad in ("abc", "-5", "1.2.3"):
        with pytest.raises(pb.PriceBookError):
            pb.create_entry(db, sku=f"B-{bad}", item="x", unit="ea",
                            cost=bad, quoted_on="2026-01-01",
                            confidence="confirmed")
    db.rollback()
    db.close()


def test_update_snapshots_prior_values_into_history(app):
    db = _db(app)
    pb.update_entry(db, "2X4-STUD", item="2x4x8 SPF stud", unit="ea",
                    cost="5.10", supplier="NewSupplier",
                    quoted_on="2026-09-01", confidence="confirmed",
                    note="september quote")
    db.commit()
    history = pb.history_for(db, "2X4-STUD")
    assert history and history[0].change == "updated"
    assert history[0].cost == "4.00"          # the PRIOR value
    assert history[0].note == "september quote"
    current = db.query(PriceBookEntry).filter_by(sku="2X4-STUD").one()
    assert current.cost == "5.10"
    db.close()


def test_deactivated_sku_resolves_unresolved_in_new_pricing(app):
    db = _db(app)
    pb.set_active(db, "2X4-STUD", False)
    db.commit()
    db.close()
    store = _store(app)
    view = store.reprice(store.get("kitchen-smith"))
    stud = next(l for item in view.job.work_items
                for l in item.material_lines if l.sku == "2X4-STUD")
    assert stud.unit_cost.confidence == "unresolved"
    assert stud.extended is None
    store.db.rollback()
    store.db.close()


def test_price_change_never_mutates_historical_revisions(app):
    store = _store(app)
    kitchen = store.get("kitchen-smith")
    frozen = [(r.number, r.rollup.price, r.rollup.total)
              for r in kitchen.revisions]
    pb.update_entry(store.db, "2X4-STUD", item="2x4x8 SPF stud", unit="ea",
                    cost="99.99", supplier="Expensive",
                    quoted_on="2026-09-01", confidence="confirmed")
    pb.create_entry(store.db, sku="DW-12", item="Drywall sheet", unit="sheet",
                    cost="16.95", supplier="Local", quoted_on="2026-09-01",
                    confidence="confirmed")
    store.db.commit()
    store.db.expire_all()
    reopened = store.get("kitchen-smith")
    assert [(r.number, r.rollup.price, r.rollup.total)
            for r in reopened.revisions] == frozen
    # explicit Reprice uses the NEW eligible pricing
    new = store.reprice(reopened)
    stud = next(l for item in new.job.work_items
                for l in item.material_lines if l.sku == "2X4-STUD")
    assert stud.unit_cost.value == Decimal("99.99")
    store.db.rollback()
    store.db.close()


# --- price book routes -------------------------------------------------------

def test_admin_can_create_inspect_update_via_http(admin_client, app):
    from datetime import timedelta
    from webapp.db import local_date
    older, newer = (local_date() - timedelta(days=n) for n in (30, 1))   # fresh on any calendar day
    response = admin_client.post("/price-book/new", data={
        "sku": "http-1", "item": "HTTP thing", "unit": "ea",
        "cost": "3.50", "supplier": "WebCo", "quoted_on": older.isoformat(),
        "confidence": "confirmed", "_csrf": CSRF})
    assert response.status_code == 302
    page = admin_client.get("/price-book/HTTP-1")
    assert page.status_code == 200
    assert "included in pricing" in page.get_data(as_text=True)
    response = admin_client.post("/price-book/HTTP-1/update", data={
        "item": "HTTP thing", "unit": "ea", "cost": "3.75",
        "supplier": "WebCo", "quoted_on": newer.isoformat(),
        "confidence": "confirmed", "note": "bump", "_csrf": CSRF})
    assert response.status_code == 302
    html = admin_client.get("/price-book/HTTP-1").get_data(as_text=True)
    assert "3.75" in html and "3.50" in html  # current + history


def test_invalid_create_shows_named_error(admin_client):
    response = admin_client.post("/price-book/new", data={
        "sku": "BAD-1", "item": "x", "unit": "ea", "cost": "",
        "quoted_on": "", "confidence": "confirmed", "_csrf": CSRF})
    assert response.status_code == 400
    assert "never" in response.get_data(as_text=True)


def test_end_user_denied_price_book_everything(app):
    _, email, password = make_end_user(app, email="pbdeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    form = seed_csrf(c)
    assert c.get("/price-book").status_code == 403
    assert c.get("/price-book/2X4-STUD").status_code == 403
    assert c.post("/price-book/new", data={
        "sku": "EVIL", "item": "x", "unit": "ea", **form}).status_code == 403
    assert c.post("/price-book/2X4-STUD/update", data={
        "item": "x", "unit": "ea", "cost": "1", "quoted_on": "2026-01-01",
        "confidence": "confirmed", **form}).status_code == 403
    assert c.post("/price-book/2X4-STUD/deactivate",
                  data=form).status_code == 403


def test_price_book_get_routes_do_not_mutate(admin_client, app):
    db = _db(app)
    before = (db.query(PriceBookEntry).count(),
              db.query(PriceBookHistory).count())
    db.close()
    admin_client.get("/price-book")
    admin_client.get("/price-book?q=stud&filter=eligible")
    admin_client.get("/price-book/2X4-STUD")
    db = _db(app)
    after = (db.query(PriceBookEntry).count(),
             db.query(PriceBookHistory).count())
    db.close()
    assert after == before


def test_price_book_post_requires_csrf(admin_client):
    assert admin_client.post("/price-book/new", data={
        "sku": "NOCSRF", "item": "x", "unit": "ea"}).status_code == 400


# --- settings ----------------------------------------------------------------

def test_settings_persist_and_survive_restart(app, db_path):
    db = _db(app)
    settings_service.save_estimating_defaults(db, {
        "overhead_method": "per_labor_hour",
        "annual_overhead": "72000", "annual_billable_hours": "1600",
        "overhead_pct": "", "contingency_pct": "0.07",
        "target_margin_pct": "0.30", "material_tax_rate": "0",
        "labor_taxable": "",
    })
    settings_service.save_business(db, name="Runway Trades LLC",
                                   proposal_terms="Net 15.")
    db.commit()
    db.close()
    app.extensions["db_engine"].dispose()

    from webapp import create_app
    app2 = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                       "SEED_DEMO": False, "SECRET_KEY": "test",
                       "TESTING": True})
    db2 = app2.extensions["session_factory"]()
    est = settings_service.get_group(db2, "estimating_defaults")
    biz = settings_service.get_group(db2, "business")
    assert est["annual_overhead"] == "72000"
    assert est["target_margin_pct"] == "0.30"
    assert biz["name"] == "Runway Trades LLC"
    db2.close()
    app2.extensions["db_engine"].dispose()


def test_settings_validation_uses_engine_bounds(app):
    db = _db(app)
    with pytest.raises(settings_service.SettingsError, match="margin"):
        settings_service.save_estimating_defaults(db, {
            "overhead_method": "per_labor_hour",
            "annual_overhead": "60000", "annual_billable_hours": "1500",
            "overhead_pct": "", "contingency_pct": "0.05",
            "target_margin_pct": "0.99",  # engine ceiling is 0.95
            "material_tax_rate": "0", "labor_taxable": "",
        })
    with pytest.raises(settings_service.SettingsError):
        settings_service.save_burden_defaults(db, {
            "fica": "1.5", "futa_suta": "0.019", "workers_comp": "0.12",
            "general_liability": "0.024", "benefits": "0.05"})
    with pytest.raises(settings_service.SettingsError):
        settings_service.save_staleness_windows(db, {"default": "-5",
                                                     "bls:oews": "730",
                                                     "bls:ppi": "90"})
    db.rollback()
    db.close()


def test_new_jobs_use_updated_defaults_old_revisions_frozen(app):
    store = _store(app)
    kitchen_before = [(r.number, r.rollup.price)
                      for r in store.get("kitchen-smith").revisions]
    settings_service.save_estimating_defaults(store.db, {
        "overhead_method": "per_labor_hour",
        "annual_overhead": "90000", "annual_billable_hours": "1500",
        "overhead_pct": "", "contingency_pct": "0.05",
        "target_margin_pct": "0.40", "material_tax_rate": "0",
        "labor_taxable": "",
    })
    store.db.commit()
    view = store.create_job("Defaults check", "QA", "97201")
    assert view.job.settings.target_margin_pct == Decimal("0.40")
    assert view.job.settings.annual_overhead == Decimal("90000")
    store.db.expire_all()
    assert [(r.number, r.rollup.price)
            for r in store.get("kitchen-smith").revisions] == kitchen_before
    store.db.rollback()
    store.db.close()


def test_blank_overhead_is_explicit_and_produces_cost_only(app):
    """Blank never becomes an industry default; it is an explicit None and
    the new job honestly reads COST ONLY."""
    db = _db(app)
    settings_service.save_estimating_defaults(db, {
        "overhead_method": "per_labor_hour",
        "annual_overhead": "", "annual_billable_hours": "",
        "overhead_pct": "", "contingency_pct": "0.05",
        "target_margin_pct": "0.25", "material_tax_rate": "0",
        "labor_taxable": "",
    })
    db.commit()
    db.close()
    store = _store(app)
    view = store.create_job("Honest blank", "QA", "97201")
    store.db.commit()
    store2 = _store(app)
    fresh = store2.get(view.slug)
    assert fresh.job.settings.annual_overhead is None
    store.db.close()
    store2.db.close()


def test_business_identity_flows_to_proposal(admin_client, app):
    db = _db(app)
    settings_service.save_business(db, name="Visible Name Co",
                                   proposal_terms="Custom terms here.")
    db.commit()
    db.close()
    html = admin_client.get("/jobs/kitchen-smith/proposal").get_data(as_text=True)
    assert "Visible Name Co" in html
    assert "Custom terms here." in html


def test_end_user_denied_settings(app):
    _, email, password = make_end_user(app, email="setdeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    form = seed_csrf(c)
    assert c.get("/settings").status_code == 403
    assert c.post("/settings/business", data={
        "name": "Evil", "proposal_terms": "x", **form}).status_code == 403
    assert c.post("/settings/estimating", data=form).status_code == 403


def test_settings_saved_via_http(admin_client):
    response = admin_client.post("/settings/staleness", data={
        "default": "60", "bls:oews": "730", "bls:ppi": "90",
        "new_prefix": "book:WebCo", "new_days": "45", "_csrf": CSRF})
    assert response.status_code == 302
    html = admin_client.get("/settings").get_data(as_text=True)
    assert "book:WebCo" in html and "45" in html


# --- supplier CSV import -----------------------------------------------------

IMPORT_CSV = """sku,item,unit,cost,supplier,quoted_on,confidence
IMP-1,Imported widget,ea,7.25,SupplyCo,2026-08-15,confirmed
2X4-STUD,2x4x8 SPF stud,ea,4.44,SupplyCo,2026-08-20,confirmed
BAD-1,No cost confirmed,ea,,SupplyCo,,confirmed
IMP-2,Placeholder,ea,,,,seed
"""


def _upload(client, text, name="book.csv"):
    import io
    return client.post(
        "/price-book/import",
        data={"_csrf": CSRF, "file": (io.BytesIO(text.encode()), name)},
        content_type="multipart/form-data")


def test_csv_import_creates_updates_rejects_and_backs_up(admin_client, app,
                                                         db_path):
    backups = db_path.parent / "Backups"
    before = len(list(backups.glob("*"))) if backups.exists() else 0
    response = _upload(admin_client, IMPORT_CSV)
    assert response.status_code == 200, response.get_data(as_text=True)
    html = response.get_data(as_text=True)
    assert "2 created" in html and "1 updated" in html and "1 rejected" in html
    assert "line 4" in html and "never" in html  # named rejection reason
    db = _db(app)
    assert db.query(PriceBookEntry).filter_by(sku="IMP-1").one().cost == "7.25"
    stud = db.query(PriceBookEntry).filter_by(sku="2X4-STUD").one()
    assert stud.cost == "4.44"
    history = pb.history_for(db, "2X4-STUD")
    assert history[0].note == "csv import"
    assert db.query(PriceBookEntry).filter_by(
        sku="IMP-2").one().confidence == "seed"
    db.close()
    after_backups = db_path.parent / "Backups"
    assert len(list(after_backups.glob("*pre-import*"))) >= 1
    assert len(list(after_backups.glob("*"))) > before


def test_csv_import_rejects_wrong_header(admin_client):
    response = _upload(admin_client, "sku,cost\nX,1\n")
    assert response.status_code == 400
    assert "header must be exactly" in response.get_data(as_text=True)


def test_csv_import_never_mutates_revisions(admin_client, app):
    store = _store(app)
    frozen = [(r.number, r.rollup.price)
              for r in store.get("kitchen-smith").revisions]
    _upload(admin_client, IMPORT_CSV.replace("IMP-", "IMQ-"))
    store.db.expire_all()
    assert [(r.number, r.rollup.price)
            for r in store.get("kitchen-smith").revisions] == frozen
    store.db.close()


def test_csv_import_denied_to_end_users(app):
    _, email, password = make_end_user(app, email="csvdeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    seed_csrf(c)
    import io
    response = c.post("/price-book/import", data={
        "_csrf": CSRF, "file": (io.BytesIO(b"x"), "x.csv")},
        content_type="multipart/form-data")
    assert response.status_code == 403
