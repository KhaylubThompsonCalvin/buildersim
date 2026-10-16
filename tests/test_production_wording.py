"""Production wording (owner request 2026-10-15: "clean up the ux so it doesnt say demo even though its unfinished").

REQ-PW1 In production no screen a real user can reach (office, portal, crew and phone links) says demo, sample,
        simulated, not yet tested, fixture, or future: unfinished internals are not advertised.
REQ-PW2 Features that only exist as simulations are absent in production: the simulated room scan (its stages,
        its button, its provider rows) and the external price provider validation (no live adapter exists).
REQ-PW3 Device capture apps are described by what they do, never by their test status; the contractor's
        measure page lists only the ways that work from the browser and the phone link.
REQ-PW4 Demo mode (the local practice copy) keeps its honest labels unchanged.
"""
from __future__ import annotations

import re

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf

#: Words that make the product look like a demo, a test, or unfinished.
DEMO_WORDS = re.compile(
    r"\bdemos?\b|\bsample\b|simulat|not yet (field-)?tested|field-tested|built, not yet|fictional|"
    r"\bpractice\b|\bbeta\b|coming soon|\bfixture\b|\bfuture\b|canned|browser tests|docs/", re.I)


@pytest.fixture()
def prod_app(db_path, monkeypatch):
    monkeypatch.setenv("BUILDERSIM_ENV", "production")
    monkeypatch.setenv("BUILDERSIM_TRUSTED_HOSTS", "manors.example,localhost")
    monkeypatch.setenv("BUILDERSIM_EMAIL_PROVIDER", "smtp")
    monkeypatch.setenv("BUILDERSIM_SMTP_HOST", "smtp.example")
    monkeypatch.setenv("BUILDERSIM_SMTP_SENDER", "no-reply@manors.example")
    from webapp import create_app
    app = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                      "SECRET_KEY": "prod-test", "TESTING": True,
                      "EMAIL_PROVIDER": "smtp", "SERVER_NAME": None})
    yield app
    app.extensions["db_engine"].dispose()


@pytest.fixture()
def prod_admin(prod_app):
    client = prod_app.test_client()
    assert login(client).status_code == 302
    seed_csrf(client)
    return client


@pytest.fixture()
def prod_job(prod_app):
    """A job made the way a real contractor makes one (no demo seed data on it)."""
    from webapp.services.jobs import DbStore
    db = prod_app.extensions["session_factory"]()
    store = DbStore(db, prod_app.extensions["packs"], prod_app.extensions["crosswalk"])
    view = store.create_job("Turnovers - Pine Court", "Pine Court PM", "97006")
    db.commit()
    slug = view.slug
    db.close()
    return slug


def _visible(html: str) -> str:
    """Rendered words a person can read: tag text plus title, placeholder, and aria-label values."""
    html = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", html)
    attrs = " ".join(re.findall(r'(?:title|placeholder|aria-label|alt)="([^"]*)"', html))
    return re.sub(r"<[^>]+>", " ", html) + " " + attrs


def _demo_words(client, path: str) -> list[str]:
    response = client.get(path)
    assert response.status_code == 200, (path, response.status_code)
    return sorted({m.group(0) for m in DEMO_WORDS.finditer(_visible(response.get_data(as_text=True)))})


# --- REQ-PW1 -------------------------------------------------------------------------------

def test_office_pages_never_read_as_a_demo_in_production(prod_admin, prod_job):
    pages = ["/", "/admin/", "/admin/devices", "/admin/measurement-providers", "/admin/analytics",
             "/admin/users", "/admin/crews", "/schedule", "/jobs/new", "/settings", "/price-book",
             "/price-intelligence/", f"/jobs/{prod_job}", f"/jobs/{prod_job}/measure/",
             f"/jobs/{prod_job}/measure/?state=capability", f"/jobs/{prod_job}/proposal",
             f"/jobs/{prod_job}/job-sheet", f"/jobs/{prod_job}/work/new"]
    found = {path: words for path in pages if (words := _demo_words(prod_admin, path))}
    assert found == {}


def test_portal_crew_and_phone_never_read_as_a_demo_in_production(prod_app, prod_admin, prod_job):
    from webapp.models import Job, User
    db = prod_app.extensions["session_factory"]()
    _uid, email, password = make_end_user(prod_app, email="pm@pine.example")
    db.query(Job).filter_by(public_id=prod_job).one().owner_user_id = db.query(User).filter_by(email=email).one().id
    db.commit()
    db.close()
    portal = prod_app.test_client()
    login(portal, email=email, password=password)
    for path in ("/portal/", f"/portal/jobs/{prod_job}", "/portal/messages", "/portal/account"):
        assert _demo_words(portal, path) == [], path
    html = prod_admin.post(f"/jobs/{prod_job}/measure/phone-link", data={"_csrf": CSRF}).get_data(as_text=True)
    token = re.search(r"/phone/([0-9a-f]{32}\.[A-Za-z0-9_\-]+)", html).group(1)
    assert _demo_words(prod_app.test_client(), f"/phone/{token}") == []
    prod_admin.post("/admin/crews/create", data={"name": "Ana Paint", "trade": "painter", "_csrf": CSRF})
    crews = prod_admin.get("/admin/crews").get_data(as_text=True)
    public_id = re.search(r"/admin/crews/([A-Za-z0-9_\-]+)/link", crews).group(1)
    html = prod_admin.post(f"/admin/crews/{public_id}/link", data={"_csrf": CSRF}).get_data(as_text=True)
    token = re.search(r"/crew/([0-9a-f]{32}\.[A-Za-z0-9_\-]+)", html).group(1)
    assert _demo_words(prod_app.test_client(), f"/crew/{token}") == []
    for path in ("/auth/login", "/auth/signup", "/auth/forgot"):
        assert _demo_words(prod_app.test_client(), path) == [], path


def test_production_wording_names_what_works(prod_admin):
    home = prod_admin.get("/admin/").get_data(as_text=True)
    assert "built, not yet" not in home and "simulated scan" not in home
    assert "Device credentials" in home and "Measurement providers" in home
    new_job = prod_admin.get("/jobs/new").get_data(as_text=True)
    assert "Demo wages" not in new_job and "labor rates" in new_job
    settings = prod_admin.get("/settings").get_data(as_text=True)
    assert "sample wage" not in settings and "shows as a named gap" in settings


# --- REQ-PW2 -------------------------------------------------------------------------------

def test_simulated_scan_is_absent_in_production(prod_admin, prod_job):
    for state in ("permission", "ready", "scanning", "detected", "unsupported"):
        assert prod_admin.get(f"/jobs/{prod_job}/measure/state/{state}",
                              headers={"HX-Request": "true"}).status_code == 404, state
    page = prod_admin.get(f"/jobs/{prod_job}/measure/?state=permission").get_data(as_text=True)
    assert "Simulate: allow" not in page and "Enter measurements by hand" in page
    assert prod_admin.post(f"/jobs/{prod_job}/measure/scan", data={"_csrf": CSRF}).status_code == 404
    providers = prod_admin.get("/admin/measurement-providers").get_data(as_text=True)
    assert "Simulated room scan" not in providers and "External bridge fixture" not in providers
    assert "SIMULATED" not in providers and "Entered by hand" in providers


def test_price_provider_validation_is_absent_in_production(prod_admin):
    index = prod_admin.get("/price-intelligence/").get_data(as_text=True)
    assert "Provider validation" not in index and "/providers/validate" not in index
    assert "Owner decision required" not in index and "onboarding" not in index
    assert "Internal price book" in index and "Supplier CSV import" in index
    assert prod_admin.get("/price-intelligence/providers/validate").status_code == 404
    assert prod_admin.post("/price-intelligence/providers/validate",
                           data={"provider": "onebuild", "_csrf": CSRF}).status_code == 404


# --- REQ-PW3 -------------------------------------------------------------------------------

def test_measure_page_lists_only_ways_that_work_in_production(prod_admin, prod_job):
    page = prod_admin.get(f"/jobs/{prod_job}/measure/").get_data(as_text=True)
    for label in ("Entered by hand", "Import measurements", "Phone link (any phone)"):
        assert label in page, label
    for label in ("Simulated room scan", "External bridge fixture", "iOS RoomPlan", "Android ARCore"):
        assert label not in page, label


def test_device_apps_are_described_plainly(prod_admin):
    providers = prod_admin.get("/admin/measurement-providers").get_data(as_text=True)
    assert "ingestion-only" not in providers and "will register here" not in providers
    devices = prod_admin.get("/admin/devices").get_data(as_text=True)
    assert "future" not in devices and "Bearer" not in devices
    assert "Khaylub" not in devices


# --- REQ-PW4 -------------------------------------------------------------------------------

def test_demo_mode_keeps_its_honest_labels(app, admin_client):
    assert "built, not yet" in admin_client.get("/admin/").get_data(as_text=True)
    assert "Demo wages" in admin_client.get("/jobs/new").get_data(as_text=True)
    assert "stored sample wage" in admin_client.get("/settings").get_data(as_text=True)
    measure = admin_client.get("/jobs/kitchen-smith/measure/?state=capability").get_data(as_text=True)
    assert "Preview a room scan (simulated)" in measure and "simulated preview" in measure
    assert admin_client.get("/jobs/kitchen-smith/measure/state/permission",
                            headers={"HX-Request": "true"}).status_code == 200
    providers = admin_client.get("/admin/measurement-providers").get_data(as_text=True)
    assert "Simulated room scan" in providers and "SIMULATED" in providers
    assert "Provider validation" in admin_client.get("/price-intelligence/").get_data(as_text=True)
    assert admin_client.get("/price-intelligence/providers/validate").status_code == 200
    assert "DEMO WORKSPACE" in admin_client.get("/").get_data(as_text=True).upper()
