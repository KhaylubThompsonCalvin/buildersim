"""Deploying on Render (brother pilot slice 4 preparation, 2026-10-15).

REQ-RD1 Behind a known number of proxies (BUILDERSIM_PROXY_HOPS, Render: 1), links the app builds itself
        (crew and phone QR links) use the visitor's https scheme from X-Forwarded-Proto.
REQ-RD2 Without that setting the forwarded headers are ignored, so they cannot be spoofed.
REQ-RD3 The Render blueprint runs one always-on web service with a persistent disk holding the database,
        its backups, and job photos; secrets are never written in it (the public addresses are).
REQ-RD4 The app answers on every address the blueprint lists and refuses any other.
"""
from __future__ import annotations

import pathlib

import yaml

from webapp import create_app

REPO = pathlib.Path(__file__).resolve().parents[1]


def _root(monkeypatch, db_path, hops):
    if hops is None:
        monkeypatch.delenv("BUILDERSIM_PROXY_HOPS", raising=False)
    else:
        monkeypatch.setenv("BUILDERSIM_PROXY_HOPS", hops)
    app = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True, "SEED_DEMO": False,
                      "SECRET_KEY": "t", "TESTING": True})
    from flask import request

    @app.get("/_test_root")
    def _test_root():                                   # through the real WSGI stack, middleware included
        return request.url_root
    root = app.test_client().get("/_test_root", base_url="http://manors-bid.onrender.com",
                                 headers={"X-Forwarded-Proto": "https"}).get_data(as_text=True)
    app.extensions["db_engine"].dispose()
    return root


def test_links_use_https_behind_the_render_proxy(monkeypatch, db_path):
    assert _root(monkeypatch, db_path, "1").startswith("https://")


def test_forwarded_headers_are_ignored_without_the_setting(monkeypatch, db_path):
    assert _root(monkeypatch, db_path, None).startswith("http://")


def test_render_blueprint_is_one_service_with_a_disk_and_no_secrets():
    bp = yaml.safe_load((REPO / "render.yaml").read_text(encoding="utf-8"))
    (svc,) = bp["services"]
    assert svc["type"] == "web" and svc.get("numInstances", 1) == 1
    assert svc["healthCheckPath"] == "/healthz"
    assert svc["disk"]["mountPath"] == "/var/data"
    assert "--host 0.0.0.0" in svc["startCommand"] and "$PORT" in svc["startCommand"]
    env = {e["key"]: e for e in svc["envVars"]}
    assert env["BUILDERSIM_ENV"]["value"] == "production"
    assert env["BUILDERSIM_DATABASE"]["value"].startswith("/var/data/")
    assert env["BUILDERSIM_PROXY_HOPS"]["value"] == "1"
    assert env["BUILDERSIM_SECRET_KEY"].get("generateValue") is True
    # Public addresses, not secrets: kept in the blueprint so a sync sets them (manors.ai, owner's choice 2026-10-15).
    assert env["BUILDERSIM_TRUSTED_HOSTS"]["value"] == (
        "manors-bid.onrender.com,manors.ai,www.manors.ai,app.manors.ai")
    assert env["BUILDERSIM_BASE_URL"]["value"] == "https://manors.ai"
    for secret in ("BUILDERSIM_SMTP_PASSWORD", "BUILDERSIM_SMTP_USERNAME", "BUILDERSIM_ANTHROPIC_API_KEY",
                   "BUILDERSIM_BACKUP_TOKEN"):
        assert env[secret].get("sync") is False and "value" not in env[secret], secret


def test_every_blueprint_address_is_answered_and_others_refused(monkeypatch, db_path):
    (svc,) = yaml.safe_load((REPO / "render.yaml").read_text(encoding="utf-8"))["services"]
    hosts = next(e["value"] for e in svc["envVars"] if e["key"] == "BUILDERSIM_TRUSTED_HOSTS")
    monkeypatch.setenv("BUILDERSIM_TRUSTED_HOSTS", hosts)
    app = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True, "SEED_DEMO": False,
                      "SECRET_KEY": "t", "TESTING": True})
    client = app.test_client()
    for host in hosts.split(","):
        assert client.get("/healthz", base_url=f"https://{host}").status_code != 400, host
    assert client.get("/healthz", base_url="https://other.manors.ai").status_code == 400
    app.extensions["db_engine"].dispose()
