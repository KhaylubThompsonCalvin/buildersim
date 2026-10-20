"""Manors Bid brand and appeal (2026-10-12; owner's decisions).

Rename: BuilderSim is shown as "Manors Bid" everywhere a person reads it
(pages, emails); internal names (package, repo, CLI, native folders) stay.
D1 price line with how sure the number is · D2 a direct-cost subtotal per work
item · D4 search and recently used on Add work.
"""
from __future__ import annotations

import re

from tests.conftest import CSRF
from webapp.services.jobs import DbStore


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


# --- rename ------------------------------------------------------------------------

def test_no_page_says_buildersim(admin_client, client):
    for path in ("/", "/jobs/", "/jobs/kitchen-smith", "/price-book", "/admin/", "/schedule"):
        html = admin_client.get(path).get_data(as_text=True)
        assert "BuilderSim" not in html, path
        assert "· Manors Bid</title>" in html, path
    login_page = client.get("/auth/login").get_data(as_text=True)
    assert "BuilderSim" not in login_page and "Manors Bid" in login_page


def test_topbar_shows_the_product_name(admin_client):
    html = admin_client.get("/").get_data(as_text=True)
    assert '<span class="product-name" aria-label="Product">Manors Bid</span>' in html


def test_invitation_email_uses_the_new_name(app, admin_client):
    admin_client.post("/admin/users/invite", data={"_csrf": CSRF, "email": "new@test.local", "role": "end_user"})
    from webapp.models import EmailEvent
    db = app.extensions["session_factory"]()
    ev = db.query(EmailEvent).order_by(EmailEvent.id.desc()).first()
    assert "Manors Bid" in ev.subject and "BuilderSim" not in (ev.subject + (ev.body or ""))


# --- D1 price line -------------------------------------------------------------------

def test_price_line_names_open_gaps(admin_client):
    html = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    line = html[html.index('class="priceline"'):html.index('class="priceline"') + 1200]
    assert "Price" in line and "Total" in line
    assert re.search(r"\d+ of \d+ numbers sourced", line)
    assert "1 still needs a source (left out of the total)" in line


def test_price_line_on_a_fully_sourced_job(app, admin_client):
    store = _store(app)
    view = store.create_job("All sourced", "QA", "97201")
    store.db.commit()
    admin_client.post(f"/jobs/{view.slug}/work/new/framing.wall.interior",
                      data={"_csrf": CSRF, "length_ft": "12", "height_ft": "8", "spacing_in": "16"})
    html = admin_client.get(f"/jobs/{view.slug}").get_data(as_text=True)
    line = html[html.index('class="priceline"'):html.index('class="priceline"') + 1200]
    assert "4 of 4 numbers sourced" in line and "still need" not in line


# --- D2 subtotals ----------------------------------------------------------------------

def test_each_work_item_shows_its_direct_cost(admin_client):
    html = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    assert html.count('class="item-subtotal"') == 2
    # the slab carries the unresolved cement mason wage: named, never added as zero
    assert "+ 1 unsourced" in html


# --- D4 search and recently used -----------------------------------------------------------

def test_search_narrows_the_work_list(admin_client):
    html = admin_client.get("/jobs/basement-chen/work/new?q=slab").get_data(as_text=True)
    assert "Slab on grade" in html and "Drywall - hang and finish" not in html
    none = admin_client.get("/jobs/basement-chen/work/new?q=zzz").get_data(as_text=True)
    assert 'No work matches "zzz"' in none


def test_search_matches_what_you_measure(admin_client):
    html = admin_client.get("/jobs/basement-chen/work/new?q=opening").get_data(as_text=True)
    assert "Opening header - LVL" in html


def test_recently_used_work_comes_first(admin_client):
    html = admin_client.get("/jobs/basement-chen/work/new").get_data(as_text=True)
    assert "Recently used" in html
    assert html.index("Recently used") < html.index(">framing<")


# --- landing page (2026-10-12; Landing board 2026-10-20): what this is, before the login -----------------

def test_landing_explains_the_product_and_leads_to_login_and_signup(client):
    html = client.get("/").get_data(as_text=True)
    assert "One unit, from text to paid" in html and "What the AI may do" in html
    assert 'href="/auth/login"' in html and 'href="/auth/signup"' in html
    assert "$" not in html                       # no prices or price claims on the front door
    assert "[" not in html                       # no board placeholders such as [Pricing to be set]
    assert html.count("quote they sign on their phone") == 1   # said once, in the hero


def test_landing_makes_no_promise_the_app_does_not_keep(client):
    html = client.get("/").get_data(as_text=True)
    assert "your contractor connects your job" in html   # jobs are linked by hand (admin)
    for claim in ("free trial", "Book a demo", "Start free", "AI-powered", "Start your office", "weather"):
        assert claim not in html
    assert 'href="#"' not in html                         # the footer links only to pages that exist


def test_logged_in_users_skip_the_landing(admin_client):
    html = admin_client.get("/").get_data(as_text=True)
    assert "One unit, from text to paid" not in html and "Log out" in html
