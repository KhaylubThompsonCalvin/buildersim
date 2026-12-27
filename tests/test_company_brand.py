"""The contractor's company leads; Manors Bid stays the product credit (owner, 2026-10-15: "it should have his company
somewhere but the url should stay manors.ai").

REQ-CB1 With a business name saved in Settings, every page's header shows it alone (owner review 2026-10-20), and the tab title includes it.
REQ-CB2 The product credit stays at the page foot ("Manors Bid", by manors.ai), so the existing brand rules hold.
REQ-CB3 With the default name, pages look as before (no duplicate "Manors Bid").
"""
from __future__ import annotations

from webapp.services import settings as settings_service


def _set_name(app, name):
    db = app.extensions["session_factory"]()
    settings_service.save_business(db, name=name, proposal_terms="Valid 30 days.")
    db.commit()


def test_company_leads_the_header_and_title(app, admin_client):
    _set_name(app, "Supreme Commercial Painters")
    html = admin_client.get("/jobs/").get_data(as_text=True)
    assert '<span class="company-name">Supreme Commercial Painters</span>' in html
    assert '<span class="product-name" aria-label="Product">Manors Bid</span>' in html
    assert "· Supreme Commercial Painters · Manors Bid</title>" in html


def test_customers_see_the_company_too(app, client):
    _set_name(app, "Supreme Commercial Painters")
    html = client.get("/auth/login").get_data(as_text=True)
    assert "Supreme Commercial Painters" in html


def test_default_name_changes_nothing(app, admin_client):
    html = admin_client.get("/jobs/").get_data(as_text=True)
    assert 'class="company-name"' not in html and "· Manors Bid</title>" in html
