"""Shared fixtures for the webapp test suite.

A template database is built once per session: Alembic-migrated base to
head (proving the real migration path), demo-seeded, with one admin baked
in. Each test copies the template file, so tests are isolated and fast and
every app runs against a schema produced by the migrations, never
create_all.
"""
from __future__ import annotations

import shutil

import pytest

from webapp import create_app
from webapp import migrate as migrate_mod

ADMIN_EMAIL = "admin@test.local"
ADMIN_PASSWORD = "test-password-123"
CSRF = "test-csrf-token"


@pytest.fixture(scope="session")
def template_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("dbtpl") / "template.sqlite"
    migrate_mod.upgrade_to_head(str(path))
    app = create_app({
        "DATABASE": str(path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": True, "DEMO_MODE": True,
        "SECRET_KEY": "test", "TESTING": True,
    })
    from webapp import security
    from webapp.db import utcnow
    from webapp.models import User
    db = app.extensions["session_factory"]()
    db.add(User(email=ADMIN_EMAIL, role="admin", status="active",
                password_hash=security.hash_password(ADMIN_PASSWORD),
                verified_at=utcnow()))
    db.commit()
    db.close()
    app.extensions["db_engine"].dispose()
    return path


@pytest.fixture(autouse=True)
def _fresh_ip_throttle():
    """The per-IP abuse window is process-global by design; tests must not
    leak hits into each other (every test client shares one address)."""
    from webapp import security
    security._ip_window.clear()
    yield
    security._ip_window.clear()


@pytest.fixture()
def db_path(template_db, tmp_path):
    dest = tmp_path / "app.sqlite"
    shutil.copy2(template_db, dest)
    return dest


@pytest.fixture()
def app(db_path):
    app = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "DEMO_MODE": True,
        "SECRET_KEY": "test", "TESTING": True,
    })
    yield app
    app.extensions["db_engine"].dispose()


@pytest.fixture()
def client(app):
    return app.test_client()


def seed_csrf(client) -> dict:
    """Plant a CSRF token in the session; return the form field for POSTs."""
    with client.session_transaction() as session:
        session["_csrf"] = CSRF
    return {"_csrf": CSRF}


def login(client, email=ADMIN_EMAIL, password=ADMIN_PASSWORD):
    form = seed_csrf(client)
    return client.post("/auth/login", data={
        "email": email, "password": password, **form})


@pytest.fixture()
def admin_client(app):
    c = app.test_client()
    response = login(c)
    assert response.status_code == 302, "admin login must succeed"
    seed_csrf(c)
    return c


@pytest.fixture()
def session_factory(app):
    return app.extensions["session_factory"]


def make_end_user(app, email="customer@test.local",
                  password="customer-pass-123"):
    """Create an ACTIVE end user directly through the service layer."""
    from webapp import security
    from webapp.db import utcnow
    from webapp.models import User
    db = app.extensions["session_factory"]()
    user = User(email=email, role="end_user", status="active",
                password_hash=security.hash_password(password),
                verified_at=utcnow())
    db.add(user)
    db.commit()
    user_id = user.id
    db.close()
    return user_id, email, password
