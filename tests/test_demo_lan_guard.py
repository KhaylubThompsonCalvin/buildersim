"""Temporary LAN access for the demonstration (2026-10-14).

REQ-L1 When BUILDERSIM_DEMO_LAN_ALLOW lists addresses, every request from any other address is refused (403)
       before any route runs, including the phone capture link.
REQ-L2 BUILDERSIM_TRUSTED_HOSTS is honored outside production too, so a request with any other Host header
       is refused (DNS-rebinding guard).
REQ-L3 Without the variables nothing changes (the normal local demo and the test suite behave as before).
REQ-L4 The launcher's LAN plan binds one address, points the QR code at it, and never binds 0.0.0.0.
"""
from __future__ import annotations

import pytest

from scripts import manors_demo
from webapp import create_app


def _app(monkeypatch, db_path, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return create_app({"TESTING": True, "DATABASE": str(db_path), "SECRET_KEY": "t", "SEED_DEMO": False})


def test_lan_allowlist_refuses_other_addresses(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path / "a.sqlite", BUILDERSIM_DEMO_LAN_ALLOW="127.0.0.1,192.168.88.41")
    c = app.test_client()
    assert c.get("/", environ_base={"REMOTE_ADDR": "192.168.88.41"}).status_code == 200
    assert c.get("/", environ_base={"REMOTE_ADDR": "127.0.0.1"}).status_code == 200
    assert c.get("/", environ_base={"REMOTE_ADDR": "192.168.88.77"}).status_code == 403
    assert c.get("/p/anything", environ_base={"REMOTE_ADDR": "192.168.88.77"}).status_code == 403


def test_trusted_hosts_apply_outside_production(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path / "b.sqlite", BUILDERSIM_TRUSTED_HOSTS="192.168.88.29:5300")
    c = app.test_client()
    assert c.get("/", base_url="http://192.168.88.29:5300").status_code == 200
    assert c.get("/", base_url="http://evil.example:5300").status_code == 400


def test_without_the_variables_nothing_changes(monkeypatch, tmp_path):
    monkeypatch.delenv("BUILDERSIM_DEMO_LAN_ALLOW", raising=False)
    monkeypatch.delenv("BUILDERSIM_TRUSTED_HOSTS", raising=False)
    app = _app(monkeypatch, tmp_path / "c.sqlite")
    assert app.test_client().get("/", environ_base={"REMOTE_ADDR": "10.1.2.3"}).status_code == 200


def test_lan_plan_binds_one_address_and_points_the_qr_at_it():
    plan = manors_demo.lan_plan("192.168.88.29", 5300, ["192.168.88.41"])
    assert plan["host"] == "192.168.88.29" and plan["host"] != "0.0.0.0"
    assert plan["env"]["BUILDERSIM_BASE_URL"] == "http://192.168.88.29:5300"
    assert plan["env"]["BUILDERSIM_TRUSTED_HOSTS"] == "192.168.88.29:5300"
    assert plan["env"]["BUILDERSIM_DEMO_LAN_ALLOW"] == "127.0.0.1,192.168.88.29,192.168.88.41"


@pytest.mark.parametrize("bad", ["0.0.0.0", "8.8.8.8", "not-an-ip", "192.168.88.29/24"])
def test_lan_plan_refuses_unsafe_bind_addresses(bad):
    with pytest.raises(ValueError):
        manors_demo.lan_plan(bad, 5300, ["192.168.88.41"])


def test_lan_plan_refuses_public_or_wide_phone_addresses():
    with pytest.raises(ValueError):
        manors_demo.lan_plan("192.168.88.29", 5300, ["8.8.8.8"])
    with pytest.raises(ValueError):
        manors_demo.lan_plan("192.168.88.29", 5300, [])
