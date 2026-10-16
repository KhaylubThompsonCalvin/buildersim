"""The login page says what the site does for the people who sign in (owner, 2026-10-15: 'the login ux should look
nice and have something in relation to what it does').

REQ-L1 With a contractor's company set, the login page shows the turnover flow (request, quote, crew, photos, invoice),
       who signs in here (property managers, the office), and that crews use a phone link instead of an account.
REQ-L2 Without a company (the demo), the general Manors Bid panel stays.
"""
from __future__ import annotations

from webapp.services import settings as settings_service


def test_contractor_login_explains_the_turnover_flow(app, client):
    db = app.extensions["session_factory"]()
    settings_service.save_business(db, name="Supreme Demo Painters", proposal_terms="Valid 30 days.")
    db.commit()
    import html as html_lib
    html = html_lib.unescape(client.get("/auth/login").get_data(as_text=True))
    for step in ("Request", "Quote", "Crew on site", "Before and after photos", "Invoice per unit"):
        assert step in html, step
    assert "Who signs in here" in html and "Property managers" in html and "phone link" in html
    assert "Supreme Demo Painters" in html
    assert "Supreme Demo Painters' published rate card" in html and "Painters's" not in html


def test_demo_login_keeps_the_general_panel(app, client):
    html = client.get("/auth/login").get_data(as_text=True)
    assert "Bids you can defend" in html and "Who signs in here" not in html
