"""Change orders (brother pilot slice 3, 2026-10-15).

After the customer signs, scope changes on site. A change order names exactly what changed between the
signed version and the current one, why, and the price difference; the customer signs it (or declines)
the same way they signed the proposal.

REQ-CO1 The diff between the signed version and the current one lists added, removed, and changed work
        items and the total's difference.
REQ-CO2 The contractor sends a change order with a reason only when a signed version exists and the
        current version differs; it is numbered per job and records both versions and the difference.
REQ-CO3 The customer who owns the job sees the change order (what changed, why, the difference) and signs
        it with a typed name and the agree box; that also approves the current version.
REQ-CO4 The customer can decline; nothing is approved.
REQ-CO5 Another customer cannot see or sign it.
"""
from __future__ import annotations

from decimal import Decimal

from tests.conftest import CSRF
from tests.test_tier1_estimating import _customer
from webapp.services.jobs import DbStore

SLUG = "kitchen-smith"


def _store(app):
    db = app.extensions["session_factory"]()
    # demo app: the seeded jobs were priced with the sample wage, so price the same way
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"],
                   sample_wages=app.config["DEMO_MODE"])


def _sign(c, slug=SLUG):
    return c.post(f"/portal/jobs/{slug}/approve", data={"_csrf": CSRF, "signer_name": "Pat Smith", "agree": "yes"})


def _add_shed_wall(app):
    store = _store(app)
    view = store.get(SLUG)
    store.add_work_item(view, "framing.wall.interior", "Pantry wall", {"length_ft": 8, "height_ft": 9, "spacing_in": 16})
    store.db.commit()


def test_diff_names_the_added_item_and_the_price_difference(app):
    from webapp.services import changes
    c = _customer(app)
    _sign(c)
    _add_shed_wall(app)
    d = changes.diff(_store(app), _store(app).get(SLUG))
    assert [i["name"] for i in d["added"]] == ["Pantry wall"] and d["removed"] == [] and d["changed"] == []
    assert d["from_revision"] < d["to_revision"] and Decimal(d["delta"]) > 0


def test_nothing_to_change_before_a_signature_or_without_changes(app, admin_client):
    page = admin_client.get(f"/jobs/{SLUG}/change-orders/new").get_data(as_text=True)
    assert "Nothing to change yet" in page
    r = admin_client.post(f"/jobs/{SLUG}/change-orders/new", data={"_csrf": CSRF, "reason": "x"})
    assert r.status_code == 400
    c = _customer(app)
    _sign(c)
    assert "Nothing to change yet" in admin_client.get(f"/jobs/{SLUG}/change-orders/new").get_data(as_text=True)


def test_contractor_sends_a_numbered_change_order_with_a_reason(app, admin_client):
    from webapp.models import ChangeOrder
    c = _customer(app)
    _sign(c)
    _add_shed_wall(app)
    page = admin_client.get(f"/jobs/{SLUG}/change-orders/new").get_data(as_text=True)
    assert "Pantry wall" in page and "Change order" in page
    assert admin_client.post(f"/jobs/{SLUG}/change-orders/new", data={"_csrf": CSRF, "reason": " "}).status_code == 400
    r = admin_client.post(f"/jobs/{SLUG}/change-orders/new", data={"_csrf": CSRF, "reason": "Owner asked for a pantry wall"})
    assert r.status_code == 302
    co = _store(app).db.query(ChangeOrder).one()
    assert (co.number, co.status, co.reason) == (1, "sent", "Owner asked for a pantry wall")
    assert co.to_revision > co.from_revision and Decimal(co.delta) > 0
    assert "Change order 1" in admin_client.get(f"/jobs/{SLUG}").get_data(as_text=True)


def test_customer_signs_the_change_order_and_the_new_version_is_approved(app, admin_client):
    from webapp.models import ChangeOrder
    from webapp.services import approvals
    c = _customer(app)
    _sign(c)
    _add_shed_wall(app)
    admin_client.post(f"/jobs/{SLUG}/change-orders/new", data={"_csrf": CSRF, "reason": "Owner asked for a pantry wall"})
    page = c.get(f"/portal/jobs/{SLUG}").get_data(as_text=True)
    assert "Change order 1" in page and "Owner asked for a pantry wall" in page and "Pantry wall" in page
    bad = c.post(f"/portal/jobs/{SLUG}/change-orders/1/approve", data={"_csrf": CSRF, "signer_name": "Pat Smith"})
    assert bad.status_code == 400
    r = c.post(f"/portal/jobs/{SLUG}/change-orders/1/approve", data={"_csrf": CSRF, "signer_name": "Pat Smith", "agree": "yes"})
    assert r.status_code == 302
    store = _store(app)
    co = store.db.query(ChangeOrder).one()
    assert co.status == "approved" and co.signer_name == "Pat Smith" and co.decided_at is not None
    assert approvals.latest(store.db, store.get(SLUG).row.id).revision_number == co.to_revision


def test_customer_can_decline(app, admin_client):
    from webapp.models import ChangeOrder, ProposalApproval
    c = _customer(app)
    _sign(c)
    _add_shed_wall(app)
    admin_client.post(f"/jobs/{SLUG}/change-orders/new", data={"_csrf": CSRF, "reason": "Pantry wall"})
    r = c.post(f"/portal/jobs/{SLUG}/change-orders/1/decline", data={"_csrf": CSRF})
    assert r.status_code == 302
    store = _store(app)
    assert store.db.query(ChangeOrder).one().status == "declined"
    assert store.db.query(ProposalApproval).count() == 1


def test_another_customer_cannot_see_or_sign_it(app, admin_client):
    c = _customer(app)
    _sign(c)
    _add_shed_wall(app)
    admin_client.post(f"/jobs/{SLUG}/change-orders/new", data={"_csrf": CSRF, "reason": "Pantry wall"})
    other = _customer(app, slug="basement-chen", email="other@test.local")
    r = other.post(f"/portal/jobs/{SLUG}/change-orders/1/approve", data={"_csrf": CSRF, "signer_name": "X Y", "agree": "yes"})
    assert r.status_code == 404


def test_signing_the_whole_proposal_also_settles_the_pending_change_order(app, admin_client):
    from webapp.models import ChangeOrder
    c = _customer(app)
    _sign(c)
    _add_shed_wall(app)
    admin_client.post(f"/jobs/{SLUG}/change-orders/new", data={"_csrf": CSRF, "reason": "Pantry wall"})
    _sign(c)                                            # the general approve form, not the change-order form
    co = _store(app).db.query(ChangeOrder).one()
    assert co.status == "approved" and co.signer_name == "Pat Smith"
