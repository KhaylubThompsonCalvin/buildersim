"""Photo proof per unit (brother pilot, direction A, 2026-10-15).

Property managers pay a turnover crew when they can see the unit was done. The design partner's
published terms already require pictures for a heavy clean (research run manors-20261015-039a4c).

REQ-PP1 A crew photo can name its unit (for example "204") and its stage: before, after, or
        condition (a heavy clean or damage, shown before the work is charged). A bad stage is refused.
REQ-PP2 The office can tag a photo that arrived without a unit or stage (phone-link photos).
REQ-PP3 Proof groups photos by unit; a unit is proved when it has at least one before and one after.
REQ-PP4 The office proof page lists each unit with its photos and says how many units are proved.
REQ-PP5 The job's client sees the proof photos on their portal page; only staged photos are shown
        (problem photos stay internal), and nobody else can load them.
"""
from __future__ import annotations

import io
import re

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from tests.test_crew_view import JPEG, _job_id, _phone, _setup, _store
from webapp.models import Job, JobPhoto
from webapp.services import proof


@pytest.fixture(autouse=True)
def _photos(app, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")


def _send(app, token, unit="", stage="", caption=""):
    return _phone(app).post(f"/crew/{token}/job/{_job_id(app)}/photo",
                            data={"_csrf": CSRF, "kind": "photo", "unit": unit, "stage": stage,
                                  "caption": caption, "photo": (io.BytesIO(JPEG), "p.jpg")})


def _client(app):
    user_id, email, password = make_end_user(app)
    db = app.extensions["session_factory"]()
    db.query(Job).filter_by(public_id="kitchen-smith").one().owner_user_id = user_id
    db.commit()
    c = app.test_client()
    assert login(c, email=email, password=password).status_code == 302
    seed_csrf(c)
    return c


# --- REQ-PP1 ---------------------------------------------------------------------

def test_crew_photo_carries_unit_and_stage(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    assert _send(app, token, unit=" 204 ", stage="before").status_code == 302
    photo = _store(app).db.query(JobPhoto).one()
    assert (photo.unit, photo.stage) == ("204", "before")


def test_bad_stage_is_refused(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    r = _send(app, token, unit="204", stage="finished")
    assert r.status_code == 302 and "error=" in r.headers["Location"]
    assert _store(app).db.query(JobPhoto).count() == 0


def test_crew_screen_offers_unit_and_stage(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    html = _phone(app).get(f"/crew/{token}/job/{_job_id(app)}").get_data(as_text=True)
    assert 'name="unit"' in html and 'name="stage"' in html and "Condition" in html


# --- REQ-PP2 and REQ-PP3 ------------------------------------------------------------

def test_office_tags_an_untagged_photo(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    _send(app, token)
    photo = _store(app).db.query(JobPhoto).one()
    r = admin_client.post(f"/jobs/kitchen-smith/proof/{photo.public_id}",
                          data={"_csrf": CSRF, "unit": "305", "stage": "after"})
    assert r.status_code == 302
    photo = _store(app).db.query(JobPhoto).one()
    assert (photo.unit, photo.stage) == ("305", "after")


def test_units_are_proved_by_a_before_and_an_after(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    for unit, stage in [("204", "before"), ("204", "after"), ("10", "before"), ("10", "condition"), ("", "")]:
        _send(app, token, unit=unit, stage=stage)
    store = _store(app)
    p = proof.for_job(store.db, store.get("kitchen-smith").row)
    assert [u.unit for u in p.units] == ["10", "204"]           # natural order, not text order
    by = {u.unit: u for u in p.units}
    assert by["204"].proved and not by["10"].proved
    assert len(by["10"].condition) == 1 and p.proved_count == 1
    assert len(p.untagged) == 1


# --- REQ-PP4 -----------------------------------------------------------------------

def test_office_proof_page(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    for stage in ("before", "after"):
        _send(app, token, unit="204", stage=stage)
    _send(app, token, unit="205", stage="before")
    html = admin_client.get("/jobs/kitchen-smith/proof").get_data(as_text=True)
    assert "Unit 204" in html and "Unit 205" in html
    assert "1 of 2 units have before and after photos" in html
    assert "/jobs/kitchen-smith/measure/photo/" in html
    assert "/jobs/kitchen-smith/proof" in admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)


# --- REQ-PP5 -----------------------------------------------------------------------

def test_client_sees_staged_photos_only(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    _send(app, token, unit="204", stage="after")
    _send(app, token)                                     # untagged: stays internal
    store = _store(app)
    staged, internal = (store.db.query(JobPhoto).filter(JobPhoto.stage.isnot(None)).one(),
                        store.db.query(JobPhoto).filter(JobPhoto.stage.is_(None)).one())
    c = _client(app)
    html = c.get("/portal/jobs/kitchen-smith").get_data(as_text=True)
    assert "Unit 204" in html and staged.public_id in html and internal.public_id not in html
    ok = c.get(f"/portal/jobs/kitchen-smith/photos/{staged.public_id}")
    assert ok.status_code == 200 and ok.mimetype == "image/jpeg"
    assert c.get(f"/portal/jobs/kitchen-smith/photos/{internal.public_id}").status_code == 404


def test_another_client_cannot_load_proof(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    _send(app, token, unit="204", stage="after")
    photo_id = _store(app).db.query(JobPhoto).one().public_id
    _client(app)
    other_id, email, password = make_end_user(app, email="other@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    assert c.get(f"/portal/jobs/kitchen-smith/photos/{photo_id}").status_code == 404
    assert re.search("Unit 204", c.get("/portal/").get_data(as_text=True)) is None
