"""Live review fixes (owner, first look at the live app, 2026-10-20).

REQ-LR1 With a business name saved, the header shows the company only; the product credit sits at the page foot.
REQ-LR2 Dates read as plain local dates ("Oct 17", with the year when it is not this year), never 2026-10-17.
REQ-LR3 Today says what is missing in a turnover crew's words, and says nothing when nothing is missing.
REQ-LR4 A job's line table fits a phone: its source goes under the line instead of off the right edge.
"""
import re
from datetime import date, datetime

import pytest

from webapp import db as dbmod
from webapp.services import settings as settings_service


def _name(app, name="Example Turnover Painting"):
    db = app.extensions["session_factory"]()
    settings_service.save_business(db, name=name, proposal_terms="Valid 30 days.")
    db.commit()


def test_header_is_the_company_only(app, admin_client):
    _name(app)
    html = admin_client.get("/").get_data(as_text=True)
    header = re.search(r'<header class="topbar">.*?</header>', html, re.S).group(0)
    assert "Example Turnover Painting" in header
    assert "Manors Bid" not in header and "wordmark" not in header
    foot = re.search(r'<footer class="site-credit">.*?</footer>', html, re.S).group(0)
    assert "Manors Bid" in foot


def test_short_day():
    today = date(2026, 12, 26)
    assert dbmod.short_day(date(2026, 10, 7), today) == "Oct 7"
    assert dbmod.short_day(date(2025, 10, 17), today) == "Oct 17, 2025"
    assert dbmod.short_day(datetime(2026, 10, 21, 2, 30), today) == "Oct 20"    # stored UTC, evening Pacific
    assert dbmod.short_day(None, today) == ""


@pytest.mark.parametrize("path", [
    "/", "/jobs/", "/jobs/kitchen-smith", "/jobs/kitchen-smith/revisions",
    "/jobs/kitchen-smith/schedule", "/schedule", "/price-book", "/price-book/2X4-STUD", "/admin/users"])
# The lineage page is left out: it quotes stored source ids word for word, and those contain ISO dates.
def test_no_iso_dates_in_page_text(admin_client, path):
    html = admin_client.get(path).get_data(as_text=True)
    text = re.sub(r"<[^>]*>", " ", html)            # attributes (date inputs, links) may stay ISO
    assert re.findall(r"\b20\d\d-\d\d-\d\d\b", text) == []


def test_signature_date_is_the_business_day(app):
    with app.test_request_context():
        macro = app.jinja_env.get_template("components/money.html").module.day
        assert macro(datetime(2026, 10, 21, 2, 30)) == "Oct 20, 2026"
        assert macro(date(2026, 10, 21)) == "Oct 21, 2026"


def test_today_speaks_the_crews_words(app, admin_client):
    html = admin_client.get("/").get_data(as_text=True)
    assert "need a source" not in html and "needs a source" not in html and "staleness" not in html
    assert re.search(r"\d+ prices? or rates? missing", html)


def test_today_is_quiet_when_nothing_is_missing(app, admin_client):
    db = app.extensions["session_factory"]()
    from webapp.models import Job
    for j in db.query(Job).all():
        db.delete(j)
    db.commit()
    assert "missing" not in admin_client.get("/").get_data(as_text=True)


def test_job_lines_use_the_phone_layout(admin_client):
    assert 'class="ledger ledger-lines"' in admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
