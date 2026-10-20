"""Camera measuring comes first (owner, 2026-10-15: 'the most important feature for this is the camera measurement').

Found by walking the live site with Playwright: the camera panel sat under the hand-entry card, a simulated scan button
showed on the real site, the board instructions still said 'check one square' although the board's width and height
are what the phone asks for, and the phone page put photo measuring third with cramped board-size boxes.

REQ-MU1 Desktop Measure page: the phone-camera panel comes before the other ways, and the board instructions ask for
        the board's width and height.
REQ-MU2 The simulated room scan button appears only on the demo site.
REQ-MU3 Phone page: 'Measure from a photo' is the first section, the board sizes have their own labels, and the
        contractor's company is named at the top.
"""
from __future__ import annotations

import re

from tests.conftest import CSRF
from webapp.services import settings as settings_service


def test_desktop_puts_the_camera_first(app, admin_client):
    html = admin_client.get("/jobs/kitchen-smith/measure/?state=capability").get_data(as_text=True)
    assert html.index("Measure with a phone's camera") < html.index("How else are you measuring?")
    assert "width and height" in html and "check one square" not in html


def test_simulated_scan_only_on_the_demo_site(app, admin_client):
    assert "Preview a room scan (simulated)" in admin_client.get("/jobs/kitchen-smith/measure/?state=capability").get_data(as_text=True)
    app.config["DEMO_MODE"] = False
    assert "Preview a room scan (simulated)" not in admin_client.get("/jobs/kitchen-smith/measure/?state=capability").get_data(as_text=True)


def test_phone_page_leads_with_photo_measuring(app, admin_client):
    db = app.extensions["session_factory"]()
    settings_service.save_business(db, name="Supreme Demo Painters", proposal_terms="Valid 30 days.")
    db.commit()
    html = admin_client.post("/jobs/kitchen-smith/measure/phone-link", data={"_csrf": CSRF}).get_data(as_text=True)
    token = re.search(r"/phone/([0-9a-f]{32}\.[A-Za-z0-9_\-]+)", html).group(1)
    page = app.test_client().get(f"/phone/{token}").get_data(as_text=True)
    assert page.index("Measure from a photo") < page.index("Take photos") < page.index("Send a size")
    assert "Board width (mm)" in page and "Board height (mm)" in page
    assert "Supreme Demo Painters" in page
