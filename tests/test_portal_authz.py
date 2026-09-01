"""End-user portal and object-level authorization.

User A must not reach User B's job by navigation, guessed URL, changed
identifier, form submission, HTMX request, or direct HTTP request. End
users must never reach internal economics or admin surfaces.
"""
from __future__ import annotations

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.models import Job, Message, User


def _assign(app, user_id: int, slug: str):
    db = app.extensions["session_factory"]()
    job = db.query(Job).filter_by(public_id=slug).one()
    job.owner_user_id = user_id
    db.commit()
    db.close()


def _end_user_client(app, email, password):
    c = app.test_client()
    assert login(c, email=email, password=password).status_code == 302
    seed_csrf(c)
    return c


def test_end_user_sees_own_job_and_proposal(app):
    user_id, email, password = make_end_user(app)
    _assign(app, user_id, "kitchen-smith")
    c = _end_user_client(app, email, password)

    home = c.get("/portal/").get_data(as_text=True)
    assert "Kitchen remodel" in home

    page = c.get("/portal/jobs/kitchen-smith")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Proposal" in html and "Scope of work" in html


def test_portal_proposal_leaks_no_internal_economics(app):
    user_id, email, password = make_end_user(app)
    _assign(app, user_id, "kitchen-smith")
    c = _end_user_client(app, email, password)
    import re
    html = c.get("/portal/jobs/kitchen-smith").get_data(as_text=True)
    text = re.sub(r"<[^>]+>", " ", html).lower()
    for word in ("margin", "markup", "overhead", "burden", "break even",
                 "direct cost", "wage", "workers comp"):
        assert word not in text, word


def test_end_user_cannot_reach_another_users_job(app):
    a_id, a_email, a_pass = make_end_user(app, email="a@test.local")
    b_id, b_email, b_pass = make_end_user(app, email="b@test.local")
    _assign(app, a_id, "kitchen-smith")
    _assign(app, b_id, "basement-chen")
    c = _end_user_client(app, a_email, a_pass)
    # guessed / changed identifier: 404, not 403 (no existence leak)
    assert c.get("/portal/jobs/basement-chen").status_code == 404
    assert c.get("/portal/jobs/deck-ngo").status_code == 404
    assert c.get("/portal/jobs/kitchen-smith").status_code == 200


@pytest.mark.parametrize("path", [
    "/admin/", "/admin/users", "/admin/database", "/admin/outbox",
    "/admin/communications",
])
def test_end_user_denied_admin_surfaces(app, path):
    _, email, password = make_end_user(app, email="deny@test.local")
    c = _end_user_client(app, email, password)
    assert c.get(path).status_code == 403


@pytest.mark.parametrize("path", [
    "/jobs/kitchen-smith",                # internal estimate
    "/jobs/kitchen-smith/lineage",        # provider internals
    "/jobs/kitchen-smith/revisions",
    "/jobs/kitchen-smith/proposal",       # internal preview route
    "/jobs/kitchen-smith/measure/",
    "/price-book", "/settings", "/jobs/", "/jobs/new",
])
def test_end_user_denied_internal_estimating(app, path):
    _, email, password = make_end_user(app, email="deny2@test.local")
    c = _end_user_client(app, email, password)
    assert c.get(path).status_code == 403


def test_end_user_cannot_reprice_via_direct_post(app):
    user_id, email, password = make_end_user(app, email="deny3@test.local")
    _assign(app, user_id, "kitchen-smith")
    c = _end_user_client(app, email, password)
    response = c.post("/jobs/kitchen-smith/reprice", data={"_csrf": CSRF})
    assert response.status_code == 403


def test_end_user_sees_only_their_messages(app):
    a_id, a_email, a_pass = make_end_user(app, email="ma@test.local")
    b_id, b_email, b_pass = make_end_user(app, email="mb@test.local")
    db = app.extensions["session_factory"]()
    db.add(Message(user_id=a_id, kind="custom", subject="For A only",
                   body="private to A"))
    db.add(Message(user_id=b_id, kind="custom", subject="For B only",
                   body="private to B"))
    db.commit()
    db.close()
    c = _end_user_client(app, a_email, a_pass)
    html = c.get("/portal/messages").get_data(as_text=True)
    assert "For A only" in html
    assert "For B only" not in html


def test_root_redirects_end_user_to_portal(app):
    _, email, password = make_end_user(app, email="root@test.local")
    c = _end_user_client(app, email, password)
    response = c.get("/")
    assert response.status_code == 302
    assert "/portal" in response.headers["Location"]
