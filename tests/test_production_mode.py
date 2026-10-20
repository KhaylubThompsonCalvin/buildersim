"""Production-like configuration acceptance, locally, with no external
services: fail-safe boot, dev features absent, secure settings active,
health endpoint honest, waitress serves."""
from __future__ import annotations

import threading
import urllib.request

import pytest

from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, login


@pytest.fixture()
def prod_app(db_path, monkeypatch):
    monkeypatch.setenv("BUILDERSIM_ENV", "production")
    monkeypatch.setenv("BUILDERSIM_TRUSTED_HOSTS",
                       "manors.example,localhost")
    monkeypatch.setenv("BUILDERSIM_EMAIL_PROVIDER", "smtp")
    monkeypatch.setenv("BUILDERSIM_SMTP_HOST", "smtp.example")
    monkeypatch.setenv("BUILDERSIM_SMTP_SENDER", "no-reply@manors.example")
    from webapp import create_app
    # TESTING pins the provider to outbox unless a test opts in
    # explicitly, which this production-shaped fixture does.
    app = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                      "SECRET_KEY": "prod-test", "TESTING": True,
                      "EMAIL_PROVIDER": "smtp", "SERVER_NAME": None})
    yield app
    app.extensions["db_engine"].dispose()


def test_production_disables_dev_features_and_secures_cookies(prod_app):
    assert prod_app.config["PRODUCTION"] is True
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    assert prod_app.config["SEED_DEMO"] is False
    assert prod_app.config["DEMO_MODE"] is False
    client = prod_app.test_client()
    login(client)
    # dev outbox does not exist in production
    assert client.get("/admin/outbox").status_code == 404
    # no demo ribbon
    page = client.get("/",
                      follow_redirects=True)
    assert "Demo workspace" not in page.get_data(as_text=True)


def test_production_blocks_simulated_providers_everywhere(prod_app):
    from webapp.services.measurement import all_providers
    by_id = {info.id: info for info, _p in all_providers(production=True)}
    assert by_id["sim-roomplan"].available is False
    client = prod_app.test_client()
    login(client)
    html = client.get("/admin/measurement-providers").get_data(as_text=True)
    # development stand-ins are not listed at all in a real workspace (2026-10-15)
    assert "Simulated room scan" not in html and "SIMULATED" not in html
    assert "Entered by hand" in html


def test_healthz_reports_honestly(prod_app):
    client = prod_app.test_client()
    response = client.get("/healthz")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "ok"
    assert payload["database"] is True
    assert payload["migrations_current"] is True


def test_waitress_serves_the_app(app):
    """The production WSGI server actually serves requests."""
    from waitress.server import create_server
    server = create_server(app, host="127.0.0.1", port=0)
    port = server.effective_port
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/healthz", timeout=5) as response:
            assert response.status == 200
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/static/css/app.css",
                timeout=5) as response:
            assert response.status == 200
            assert b"--paper" in response.read()
    finally:
        server.close()


def test_email_status_command_never_prints_secrets(prod_app, monkeypatch):
    monkeypatch.setenv("BUILDERSIM_SMTP_PASSWORD", "super-secret-value")
    result = prod_app.test_cli_runner().invoke(args=["email-status"])
    assert result.exit_code == 0, result.output
    assert "provider: smtp" in result.output
    assert "BUILDERSIM_SMTP_PASSWORD: set" in result.output
    assert "super-secret-value" not in result.output
