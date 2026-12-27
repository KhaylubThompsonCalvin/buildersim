"""Customer-facing UX fixes from the design review (2026-10-15).

REQ-CX1 The proposal scope reads in plain words: a "Details" column, rate-card work described as
        "2 bed 1 bath, walls and trim" and "3 doors repainted" (no "ea", no zero counts), the pack's
        short name as the work, and an "Amount" column for rate-card items.
REQ-CX2 Money shows with "$" and thousands separators on the portal invoice list and the invoice.
REQ-CX3 The invoice states its status in words, names the signed proposal by date and signer, and
        its Back and Print links are buttons.
REQ-CX4 The portal status badge uses customer words (Approved, Proposal, Draft, Done, Not going ahead).
REQ-CX5 Photo proof shows Before and After side by side, says "Photos complete", and counts the
        units named in the job's work items; the customer sees only units with photos.
"""
from __future__ import annotations

from types import SimpleNamespace

from tests.conftest import CSRF, login, seed_csrf
from tests.test_invoices import _bill, _store, turnover  # noqa: F401 (fixture)
from webapp.models import Job, JobPhoto


def _customer(app, turnover):  # noqa: F811
    c = app.test_client()
    login(c, email=turnover["email"], password=turnover["password"])
    seed_csrf(c)
    return c


def _day(d):
    from datetime import datetime
    from webapp.db import local_date
    d = local_date(d) if isinstance(d, datetime) else d      # stored UTC: shown as the business day
    return f"{d:%b} {d.day}, {d.year}"


# --- REQ-CX1 --------------------------------------------------------------------------

def test_rate_card_scope_reads_in_plain_words(app, admin_client, turnover):  # noqa: F811
    for html in (admin_client.get(f"/jobs/{turnover['slug']}/proposal").get_data(as_text=True),
                 _customer(app, turnover).get(f"/portal/jobs/{turnover['slug']}").get_data(as_text=True)):
        assert "<th>Details</th>" in html and "Dimensions" not in html
        assert "<th>Amount</th>" in html
        assert "2 bed 1 bath, walls and trim" in html
        assert "3 doors repainted" in html and "2 drywall repairs" in html
        assert " ea" not in html.split("Scope of work", 1)[1].split("</table>", 1)[0]
        assert "0 accent walls" not in html
        assert "(rate card" not in html and "Apartment painting" in html
        assert "$725.00" in html and "$95.00" in html and "$200.00" in html


def test_cleaning_level_and_estimated_items(app):
    from webapp.viewmodels import rate_details
    store = _store(app)
    cleaning = store.assembly("turnover.cleaning")
    item = SimpleNamespace(inputs={"unit_type": "spiff-only", "units": 1, "heavy_cleans": 0})
    assert rate_details(cleaning, item).startswith("Spiff only")
    from webapp.viewmodels import client_proposal
    p = client_proposal(store.get("kitchen-smith"), store, "Biz", "terms")
    assert all(line.amount == "" for line in p.scope)       # estimated work has no per-item price


# --- REQ-CX2 and REQ-CX3 ----------------------------------------------------------------

def test_portal_invoice_list_shows_dollars(app, turnover):  # noqa: F811
    _bill(app, turnover["slug"], "204", ["Unit 204 paint", "Unit 204 add-ons"])
    html = _customer(app, turnover).get(f"/portal/jobs/{turnover['slug']}").get_data(as_text=True)
    assert "$820.00" in html


def test_invoice_reads_in_plain_words(app, admin_client, turnover):  # noqa: F811
    inv = _bill(app, turnover["slug"], "204", ["Unit 204 paint", "Unit 204 add-ons"])
    url = f"/jobs/{turnover['slug']}/invoices/1"
    html = admin_client.get(url).get_data(as_text=True)
    assert "$820.00" in html and "$725.00" in html
    assert f"Unpaid, due {_day(inv.due_on)}" in html
    approved = _store(app).db.query(__import__("webapp.models", fromlist=["ProposalApproval"]).ProposalApproval).one()
    assert f"Signed proposal: {_day(approved.approved_at)} by Pat Manager" in html
    assert "Signed version" not in html
    assert 'class="btn"' in html and ">Back to the job<" in html and ">Print<" in html
    admin_client.post(f"{url}/paid", data={"_csrf": CSRF, "paid_on": "2026-10-20", "note": ""})
    assert "Paid Oct 20, 2026" in admin_client.get(url).get_data(as_text=True)


def test_void_invoice_says_void(app, admin_client, turnover):  # noqa: F811
    _bill(app, turnover["slug"], "204", ["Unit 204 paint"])
    url = f"/jobs/{turnover['slug']}/invoices/1"
    admin_client.post(f"{url}/void", data={"_csrf": CSRF})
    html = admin_client.get(url).get_data(as_text=True)
    assert '<span class="status">Void</span>' in html


# --- REQ-CX4 ----------------------------------------------------------------------------

def test_portal_badge_uses_customer_words(app, turnover):  # noqa: F811
    db = app.extensions["session_factory"]()
    db.query(Job).filter_by(public_id=turnover["slug"]).one().status = "won"
    db.commit()
    c = _customer(app, turnover)
    for html in (c.get("/portal/").get_data(as_text=True),
                 c.get(f"/portal/jobs/{turnover['slug']}").get_data(as_text=True)):
        assert 'badge-status-won">Approved<' in html and ">won<" not in html


# --- REQ-CX5 ----------------------------------------------------------------------------

def _proved_204(app, turnover):  # noqa: F811
    store = _store(app)
    job_id = store.get(turnover["slug"]).row.id
    for stage in ("before", "after"):
        store.db.add(JobPhoto(job_id=job_id, unit="204", stage=stage, size_bytes=1))
    store.db.commit()


def test_office_proof_counts_units_from_work_items(app, admin_client, turnover):  # noqa: F811
    _proved_204(app, turnover)
    html = admin_client.get(f"/jobs/{turnover['slug']}/proof").get_data(as_text=True)
    assert "1 of 2 units have before and after photos" in html
    assert "Unit 205: no photos yet" in html
    assert "Photos complete" in html and "· proved" not in html
    assert 'class="proof-pair"' in html


def test_customer_sees_only_units_with_photos(app, turnover):  # noqa: F811
    _proved_204(app, turnover)
    html = _customer(app, turnover).get(f"/portal/jobs/{turnover['slug']}").get_data(as_text=True)
    assert "1 of 2 units have before and after photos" in html
    assert "no photos yet" not in html and "needs a" not in html
    assert 'class="proof-pair"' in html
