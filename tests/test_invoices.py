"""Per-unit invoices (brother pilot, direction A, 2026-10-15).

A turnover crew bills each unit when it is done, at the price the property manager signed.

REQ-IN1 An invoice bills one unit: the contractor picks rate-card work items from the signed version;
        each line is the item's rate-card amount, the total is their sum (no tax: rate-card prices
        are selling prices, and the engine never taxes them).
REQ-IN2 Only signed work is billed: an invoice needs the customer's signature on the current version.
REQ-IN3 A work item is billed once (a voided invoice frees its items); estimated (cost-priced) work is
        refused, because its price is only defined for the whole job.
REQ-IN4 Invoice numbers run 1, 2, 3 across the business; the office marks an invoice paid (date and
        a note such as a check number) or void; a paid invoice cannot be voided.
REQ-IN5 The invoice page shows the unit's photo proof status; the job's client sees their invoices in
        the portal and nobody else can.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from tests.test_rate_packs import CARD
from webapp.models import Invoice, Job, JobPhoto
from webapp.services import approvals, invoices
from webapp.services.jobs import DbStore

ADDONS = {"doors_repainted": 3, "door_color_changes": 0, "accent_walls": 0, "drywall_repairs": 2,
          "door_wipes": 0, "window_treatments": 0, "heavy_cleans": 0}


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


@pytest.fixture()
def turnover(app):
    """Oak Ridge: unit 204 paint (725) and add-ons (95), unit 205 cleaning (200); signed by the client."""
    from webapp.services import pricebook
    store = _store(app)
    pricebook.import_csv(store.db, CARD.read_text(encoding="utf-8"), user=None)
    store.db.commit()
    view = store.create_job("Turnovers - Oak Ridge Apartments", "Oak Ridge PM", "97006")
    store.add_work_item(view, "turnover.apartment_paint", "Unit 204 paint", {"unit_type": "2x1", "package": "walls-trim", "units": 1})
    store.add_work_item(view, "turnover.addons", "Unit 204 add-ons", ADDONS)
    store.add_work_item(view, "turnover.cleaning", "Unit 205 clean", {"unit_type": "2x1", "units": 1, "heavy_cleans": 0})
    store.db.commit()
    user_id, email, password = make_end_user(app)
    view = store.get(view.slug)
    row = store.db.get(Job, view.row.id)
    row.owner_user_id = user_id
    from webapp.models import User
    approvals.approve(store.db, row=row, revision_number=view.revision_number, total=str(view.rollup.total),
                      user=store.db.get(User, user_id), signer_name="Pat Manager", agreed=True)
    store.db.commit()
    return {"slug": view.slug, "email": email, "password": password}


def _items(app, slug):
    v = _store(app).get(slug)
    return {i.name: str(i.id) for i in v.job.work_items}


def _bill(app, slug, unit, names):
    store = _store(app)
    ids = _items(app, slug)
    inv = invoices.create(store.db, store, store.get(slug), unit=unit, item_ids=[ids[n] for n in names], due_days=15)
    store.db.commit()
    return inv


# --- REQ-IN1 and REQ-IN4 ---------------------------------------------------------------

def test_one_unit_bills_its_signed_rate_card_work(app, turnover):
    inv = _bill(app, turnover["slug"], "204", ["Unit 204 paint", "Unit 204 add-ons"])
    assert inv.number == 1 and inv.unit == "204" and Decimal(inv.total) == Decimal("820.00")
    lines = invoices.lines(inv)
    assert [Decimal(ln["amount"]) for ln in lines] == [Decimal("725.00"), Decimal("45.00"), Decimal("50.00")]
    assert (inv.due_on - inv.issued_on).days == 15 and inv.status == "sent"
    second = _bill(app, turnover["slug"], "205", ["Unit 205 clean"])
    assert second.number == 2 and Decimal(second.total) == Decimal("200.00")


def test_paid_and_void(app, turnover):
    inv = _bill(app, turnover["slug"], "204", ["Unit 204 paint"])
    store = _store(app)
    inv = store.db.get(Invoice, inv.id)
    invoices.mark_paid(store.db, inv, paid_on_raw="2026-10-20", note="check 1042")
    assert inv.status == "paid" and str(inv.paid_on) == "2026-10-20" and inv.paid_note == "check 1042"
    with pytest.raises(invoices.InvoiceError):
        invoices.void(store.db, inv)


# --- REQ-IN2 and REQ-IN3 ------------------------------------------------------------------

def test_unsigned_changes_cannot_be_billed(app, turnover):
    store = _store(app)
    store.add_work_item(store.get(turnover["slug"]), "turnover.cleaning", "Unit 206 clean", {"unit_type": "studio", "units": 1, "heavy_cleans": 0})
    store.db.commit()
    with pytest.raises(invoices.InvoiceError, match="sign"):
        _bill(app, turnover["slug"], "206", ["Unit 206 clean"])


def test_an_item_is_billed_once_until_voided(app, turnover):
    inv = _bill(app, turnover["slug"], "204", ["Unit 204 paint"])
    with pytest.raises(invoices.InvoiceError, match="already billed"):
        _bill(app, turnover["slug"], "204", ["Unit 204 paint"])
    store = _store(app)
    invoices.void(store.db, store.db.get(Invoice, inv.id))
    store.db.commit()
    assert _bill(app, turnover["slug"], "204", ["Unit 204 paint"]).number == 2


def test_estimated_work_is_refused(app):
    store = _store(app)
    view = store.get("kitchen-smith")
    with pytest.raises(invoices.InvoiceError):
        invoices.create(store.db, store, view, unit="1", item_ids=[str(view.job.work_items[0].id)], due_days=30)


# --- web: office and portal (REQ-IN5) --------------------------------------------------------

def test_office_creates_and_prints_an_invoice(app, admin_client, turnover):
    slug = turnover["slug"]
    form = admin_client.get(f"/jobs/{slug}/invoices/new").get_data(as_text=True)
    assert "Unit 204 paint" in form and "725.00" in form
    ids = _items(app, slug)
    r = admin_client.post(f"/jobs/{slug}/invoices/new", data={
        "_csrf": CSRF, "unit": "204", "due_days": "15", "item": [ids["Unit 204 paint"], ids["Unit 204 add-ons"]]})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/jobs/{slug}/invoices/1")
    html = admin_client.get(f"/jobs/{slug}/invoices/1").get_data(as_text=True)
    assert "Invoice 1" in html and "Unit 204" in html and "820.00" in html and "Pat Manager" in html
    assert "No before and after photos for unit 204 yet" in html
    assert f"/jobs/{slug}/invoices/new" in admin_client.get(f"/jobs/{slug}").get_data(as_text=True)


def test_invoice_shows_proof_when_the_unit_is_proved(app, admin_client, turnover):
    store = _store(app)
    job_id = store.get(turnover["slug"]).row.id
    for stage in ("before", "after"):
        store.db.add(JobPhoto(job_id=job_id, unit="204", stage=stage, size_bytes=1))
    store.db.commit()
    _bill(app, turnover["slug"], "204", ["Unit 204 paint"])
    html = admin_client.get(f"/jobs/{turnover['slug']}/invoices/1").get_data(as_text=True)
    assert "Unit 204 has before and after photos" in html


def test_client_sees_own_invoices_only(app, turnover):
    _bill(app, turnover["slug"], "204", ["Unit 204 paint", "Unit 204 add-ons"])
    c = app.test_client()
    login(c, email=turnover["email"], password=turnover["password"])
    seed_csrf(c)
    assert "Invoice 1" in c.get(f"/portal/jobs/{turnover['slug']}").get_data(as_text=True)
    page = c.get(f"/portal/jobs/{turnover['slug']}/invoices/1")
    assert page.status_code == 200 and "820.00" in page.get_data(as_text=True)
    _, email, password = make_end_user(app, email="other@test.local")
    other = app.test_client()
    login(other, email=email, password=password)
    assert other.get(f"/portal/jobs/{turnover['slug']}/invoices/1").status_code == 404


# --- found in the browser check (2026-10-15) ------------------------------------------------------

def test_invoice_says_how_to_pay(app, admin_client, turnover):
    from webapp.services import settings as settings_service
    _bill(app, turnover["slug"], "204", ["Unit 204 paint"])
    assert "add how to pay in Settings" in admin_client.get(f"/jobs/{turnover['slug']}/invoices/1").get_data(as_text=True)
    db = app.extensions["session_factory"]()
    settings_service.save_business(db, name="Supreme Demo Painters", proposal_terms="Valid 30 days.",
                                   payment_instructions="Check to Supreme Demo Painters, or Zelle 555-0100.")
    db.commit()
    html = admin_client.get(f"/jobs/{turnover['slug']}/invoices/1").get_data(as_text=True)
    assert "How to pay" in html and "Zelle 555-0100" in html and "Supreme Demo Painters" in html


def test_settings_form_saves_how_to_pay(app, admin_client):
    r = admin_client.post("/settings/business", data={"_csrf": CSRF, "name": "Demo Co", "proposal_terms": "Valid 30 days.",
                                                      "payment_instructions": "Check by mail."})
    assert r.status_code == 302
    assert "Check by mail." in admin_client.get("/settings").get_data(as_text=True)


def test_rate_card_scope_hides_zero_counts(app, turnover):
    c = app.test_client()
    login(c, email=turnover["email"], password=turnover["password"])
    html = c.get(f"/portal/jobs/{turnover['slug']}").get_data(as_text=True)
    assert "3 doors repainted" in html and "2 drywall repairs" in html and "2 bed 1 bath, walls and trim" in html
    assert "color change 0" not in html and "Accent walls 0" not in html
    assert "walls, walls and trim, walls trim and ceiling" not in html


# --- ways to pay (owner, 2026-10-15: "add multiple ways to pay ... a skeleton for now") -------------------

def test_invoice_lists_each_way_to_pay_that_is_set(app, admin_client, turnover):
    from webapp.services import settings as settings_service
    db = app.extensions["session_factory"]()
    settings_service.save_business(db, name="Supreme Demo Painters", proposal_terms="Valid 30 days.",
                                   pay_check="Supreme Demo Painters", pay_zelle="555-0100", pay_link="https://pay.example/demo")
    db.commit()
    _bill(app, turnover["slug"], "204", ["Unit 204 paint"])
    html = admin_client.get(f"/jobs/{turnover['slug']}/invoices/1").get_data(as_text=True)
    assert "Check payable to Supreme Demo Painters" in html and "Zelle: 555-0100" in html
    assert "https://pay.example/demo" in html and "Payment app" not in html


def test_settings_form_has_the_ways_to_pay(app, admin_client):
    r = admin_client.post("/settings/business", data={"_csrf": CSRF, "name": "Demo Co", "proposal_terms": "Valid 30 days.",
                                                      "pay_app": "Venmo @demo"})
    assert r.status_code == 302
    html = admin_client.get("/settings").get_data(as_text=True)
    for field in ("pay_check", "pay_zelle", "pay_app", "pay_link", "payment_instructions"):
        assert f'name="{field}"' in html
    assert "Venmo @demo" in html
