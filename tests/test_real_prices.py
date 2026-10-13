"""Real prices and real updates (2026-10-12).

REQ-R1 The contractor enters a base hourly wage per trade; it prices labor ahead of the
       stored sample wage, with its date, and burden still applies on top.
REQ-R2 The demo banner says only what the data supports: all sample, some sample, or none.
REQ-R3 Sample notes on a job appear only when that job uses a sample price.
REQ-R4 When the price book or labor rates change, an estimate keeps its prices, says how
       many changed, and shows old and new side by side; nothing changes until the
       contractor applies them (a new price version; the old one is kept).
Pattern: cost catalogs with spreadsheet import and "review differences, then apply"
updates, from public pages of contractor estimating tools (2026-10-12).
"""
from __future__ import annotations

from decimal import Decimal

from tests.conftest import CSRF
from webapp.models import PriceBookEntry
from webapp.services import data_status, price_updates, pricebook
from webapp.services.jobs import DbStore

ALL_SAMPLE = "Demo workspace: sample data throughout. Prices are samples, not real quotes."


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def _rates(client, **wages):
    data = {"_csrf": CSRF}
    data.update({f"wage_{soc}": v for soc, v in wages.items()})
    return client.post("/settings/labor-rates", data=data)


def _labor_sources(view):
    return {line.soc_code: line.base_wage for item in view.job.work_items for line in item.labor_lines}


def _make_real(store):
    """Turn every sample book row into the contractor's own quote."""
    for e in store.db.query(PriceBookEntry).filter_by(active=True, confidence="confirmed").all():
        if e.cost and (e.supplier or "").startswith("Golden"):
            pricebook.update_entry(store.db, e.sku, item=e.item, unit=e.unit, cost=e.cost,
                                   supplier="Rivera Lumber", quoted_on="2026-10-10",
                                   confidence="confirmed")
    store.db.commit()


# --- REQ-R1 -------------------------------------------------------------------

def test_contractor_rate_prices_labor_ahead_of_the_sample_wage(app, admin_client):
    assert _rates(admin_client, **{"47-2031": "38.50"}).status_code == 302
    store = _store(app)
    view = store.get("deck-ngo")
    store.reprice(view)
    store.db.commit()
    wage = _labor_sources(_store(app).get("deck-ngo"))["47-2031"]
    assert wage.value == Decimal("38.50") and wage.source == "rate:contractor:47-2031"
    assert wage.confidence == "confirmed" and wage.as_of is not None


def test_a_rate_fills_a_trade_that_was_always_a_gap(app, admin_client):
    store = _store(app)
    view = store.create_job("Drywall only", "QA", "97201")
    store.add_work_item(view, "drywall.hang_finish", "Wall", {"wall_sf": "100"})
    store.db.commit()
    assert not _labor_sources(_store(app).get(view.slug))["47-2081"].included
    _rates(admin_client, **{"47-2081": "31"})
    fresh = _store(app)
    fresh.reprice(fresh.get(view.slug))
    fresh.db.commit()
    wage = _labor_sources(_store(app).get(view.slug))["47-2081"]
    assert wage.included and wage.value == Decimal("31.00")


def test_bad_rates_are_refused_and_nothing_is_saved(app, admin_client):
    for bad in ("abc", "0", "-4", "900"):
        assert _rates(admin_client, **{"47-2031": bad}).status_code == 400
    html = admin_client.get("/settings").get_data(as_text=True)
    assert "Your labor rates" in html and 'name="wage_47-2031"' in html
    assert "· entered" not in html.split('id="labor-rates"')[1].split("</section>")[0]


def test_unchanged_rate_keeps_its_date(app, admin_client):
    from webapp.services.labor_rates import get_rates
    _rates(admin_client, **{"47-2031": "38.50"})
    store = _store(app)
    first = get_rates(store.db)["47-2031"]["as_of"]
    store.db.close()
    _rates(admin_client, **{"47-2031": "38.50", "47-2141": "29"})
    rates = get_rates(_store(app).db)
    assert rates["47-2031"]["as_of"] == first and "47-2141" in rates


# --- REQ-R2 and REQ-R3 -----------------------------------------------------------

def test_banner_is_unchanged_while_everything_is_sample(admin_client):
    assert ALL_SAMPLE in admin_client.get("/").get_data(as_text=True)


def test_banner_counts_what_is_still_sample(app, admin_client):
    store = _store(app)
    e = store.db.query(PriceBookEntry).filter_by(sku="2X4-STUD").one()
    pricebook.update_entry(store.db, e.sku, item=e.item, unit=e.unit, cost="4.25",
                           supplier="Rivera Lumber", quoted_on="2026-10-10", confidence="confirmed")
    store.db.commit()
    s = data_status.status(_store(app).db)
    html = admin_client.get("/").get_data(as_text=True)
    assert ALL_SAMPLE not in html
    assert f"{s.sample} of {s.priced} material prices are samples" in html
    assert "the carpenter wage is a sample" in html


def test_banner_says_everything_is_yours_when_it_is(app, admin_client):
    _make_real(_store(app))
    _rates(admin_client, **{"47-2031": "38.50"})
    html = admin_client.get("/").get_data(as_text=True)
    assert "Every price and labor rate is yours." in html and "samples" not in html.split("</div>")[0]


def test_sample_notes_leave_a_job_once_it_uses_no_sample(app, admin_client):
    assert "SAMPLE DATA" in admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    _make_real(_store(app))
    _rates(admin_client, **{"47-2031": "38.50"})
    admin_client.post("/jobs/deck-ngo/reprice", data={"_csrf": CSRF})
    html = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "SAMPLE DATA" not in html and ">SAMPLE</span>" not in html


# --- REQ-R4 -------------------------------------------------------------------

def test_a_price_change_is_shown_but_not_applied(app, admin_client):
    store = _store(app)
    before = store.get("deck-ngo").rollup.total
    e = store.db.query(PriceBookEntry).filter_by(sku="NAILS-16D").one()
    pricebook.update_entry(store.db, e.sku, item=e.item, unit=e.unit, cost="71.00",
                           supplier="Rivera Lumber", quoted_on="2026-10-10", confidence="confirmed")
    store.db.commit()
    view = _store(app).get("deck-ngo")
    found = price_updates.changes(_store(app), view)
    stud = [c for c in found if c.kind == "material" and c.new.value == Decimal("71.00")]
    assert stud and stud[0].old.value != Decimal("71.00")
    assert view.rollup.total == before                          # sealed: nothing changed
    est = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "changed</strong> since this version was priced" in est
    page = admin_client.get("/jobs/deck-ngo/price-updates").get_data(as_text=True)
    assert "book:Rivera Lumber" in page and "Apply today's prices" in page


def test_applying_makes_a_new_version_and_clears_the_notice(app, admin_client):
    store = _store(app)
    versions = len(store.get("deck-ngo").revisions)
    _rates(admin_client, **{"47-2031": "38.50"})
    assert "Review the changes" in admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    admin_client.post("/jobs/deck-ngo/reprice", data={"_csrf": CSRF})
    fresh = _store(app).get("deck-ngo")
    assert len(fresh.revisions) == versions + 1
    assert price_updates.changes(_store(app), fresh) == []
    assert "Review the changes" not in admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    page = admin_client.get("/jobs/deck-ngo/price-updates").get_data(as_text=True)
    assert "Every price in this estimate matches" in page


def test_estimate_note_names_only_the_samples_the_job_uses(app, admin_client):
    _rates(admin_client, **{"47-2031": "38.50"})
    admin_client.post("/jobs/deck-ngo/reprice", data={"_csrf": CSRF})
    html = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "some material prices come from a fictional supplier" in html
    assert "stored sample wage file" not in html
