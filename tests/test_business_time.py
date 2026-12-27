"""Business time zone (owner report 2026-10-20: Today showed Wed, Oct 21 on Tue, Oct 20 evening, Pacific).

REQ-TZ1 Storage stays naive UTC; every business date ("today", priced on, invoice dates) is the date in the
        business time zone (BUILDERSIM_TIMEZONE, default America/Los_Angeles).
REQ-TZ2 Times on screens are shown in the business zone, never labelled UTC.
"""
from datetime import datetime, date

from webapp import db as dbmod


def test_evening_pacific_is_still_today(monkeypatch):
    monkeypatch.delenv("BUILDERSIM_TIMEZONE", raising=False)
    utc = datetime(2026, 10, 21, 2, 30)            # 7:30 PM PDT on Tue Oct 20
    assert dbmod.local_date(utc) == date(2026, 10, 20)
    assert dbmod.to_local(utc).strftime("%H:%M") == "19:30"


def test_winter_offset(monkeypatch):
    monkeypatch.delenv("BUILDERSIM_TIMEZONE", raising=False)
    assert dbmod.to_local(datetime(2026, 12, 1, 7, 0)).strftime("%H:%M") == "23:00"   # PST, UTC-8


def test_zone_setting_and_bad_value(monkeypatch):
    monkeypatch.setenv("BUILDERSIM_TIMEZONE", "America/New_York")
    assert dbmod.local_date(datetime(2026, 10, 21, 3, 30)) == date(2026, 10, 20)
    monkeypatch.setenv("BUILDERSIM_TIMEZONE", "Not/AZone")
    assert dbmod.to_local(datetime(2026, 10, 21, 2, 30)).strftime("%H:%M") == "19:30"


def test_template_filter(app):
    f = app.jinja_env.filters["local"]
    assert f(datetime(2026, 10, 21, 2, 5), "%I:%M %p") == "7:05 PM"
    assert f(None) == ""


def test_today_page_uses_the_business_day(app, admin_client, monkeypatch):
    import webapp.routes.pages as pages
    monkeypatch.setattr(pages, "utcnow", lambda: datetime(2026, 10, 21, 2, 30))
    html = admin_client.get("/").get_data(as_text=True)
    assert "Tue, Oct 20" in html


def test_no_utc_labels_in_templates():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "webapp" / "templates"
    hits = [str(p) for p in root.rglob("*.html") if " UTC" in p.read_text(encoding="utf-8")]
    assert hits == []
