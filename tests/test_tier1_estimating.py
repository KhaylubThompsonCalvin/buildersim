"""Tier 1 estimating (2026-10-12), from the contractor software benchmark study.

R4 The contractor can see and change a job's status.
R1 The contractor can add any available assembly to a job and see priced lines with sources.
R2 A confirmed measurement can fill any assembly input of the same unit; the work item
   records which measurement each input came from.
R3 The customer can approve a proposal in the portal with a typed signature; the approval
   records who, when, and which price version; the job becomes Won.
Traceability: owner vault, "Product Study - Contractor Software Benchmark (2026-10-12)", P4.
"""
from __future__ import annotations

from tests.conftest import CSRF
from webapp.services.jobs import DbStore


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


# --- R4 job status ---------------------------------------------------------------

def test_contractor_changes_job_status(app, admin_client):
    r = admin_client.post("/jobs/basement-chen/status", data={"_csrf": CSRF, "status": "bid"})
    assert r.status_code == 302
    store = _store(app)
    assert store.get("basement-chen").row.status == "bid"
    html = admin_client.get("/jobs/basement-chen").get_data(as_text=True)
    assert '<option value="bid" selected>' in html


def test_unknown_status_is_refused_and_nothing_changes(app, admin_client):
    before = _store(app).get("basement-chen").row.status
    r = admin_client.post("/jobs/basement-chen/status", data={"_csrf": CSRF, "status": "maybe"})
    assert r.status_code == 400
    assert _store(app).get("basement-chen").row.status == before


def test_status_change_never_reprices(app, admin_client):
    store = _store(app)
    revisions = len(store.get("kitchen-smith").row.revisions)
    admin_client.post("/jobs/kitchen-smith/status", data={"_csrf": CSRF, "status": "won"})
    fresh = _store(app).get("kitchen-smith")
    assert len(fresh.row.revisions) == revisions
    assert fresh.row.status == "won"


def test_jobs_list_filters_every_status(admin_client):
    html = admin_client.get("/jobs/?status=lost").get_data(as_text=True)
    for s in ("draft", "bid", "won", "lost", "complete"):
        assert f'<option value="{s}"' in html


# --- R1 add any assembly ---------------------------------------------------------

def test_every_assembly_is_offered_and_its_form_renders(app, admin_client):
    html = admin_client.get("/jobs/basement-chen/work/new").get_data(as_text=True)
    store = _store(app)
    ids = [a.id for group in store.assemblies_by_trade().values() for a in group]
    assert len(ids) == 23
    for assembly_id in ids:
        assert f"/jobs/basement-chen/work/new/{assembly_id}" in html
        assert admin_client.get(f"/jobs/basement-chen/work/new/{assembly_id}").status_code == 200


def test_add_drywall_and_slab_to_one_job_with_sources(app, admin_client):
    store = _store(app)
    view = store.create_job("Two kinds of work", "QA", "97201")
    store.db.commit()
    r1 = admin_client.post(f"/jobs/{view.slug}/work/new/drywall.hang_finish",
                           data={"_csrf": CSRF, "name": "Bedroom drywall", "wall_sf": "320", "ceiling_sf": ""})
    assert r1.status_code == 302
    r2 = admin_client.post(f"/jobs/{view.slug}/work/new/concrete.slab",
                           data={"_csrf": CSRF, "length_ft": "10", "width_ft": "12", "thickness_in": "4"})
    assert r2.status_code == 302
    fresh = _store(app).get(view.slug)
    names = [w.name for w in fresh.row.work_items]
    assert names == ["Bedroom drywall", "Slab on grade"]
    assert len(fresh.row.work_items) == 2
    import json
    dry = json.loads(fresh.row.work_items[0].input_sources_json)
    assert dry["wall_sf"]["measurement"].startswith("work.")      # typed size saved as a measurement
    assert dry["ceiling_sf"] == {"default": True}                 # left empty: pack default, named
    typed = [m for m in fresh.measurements if m.key == dry["wall_sf"]["measurement"]][0]
    assert typed.source.startswith("manual:") and typed.verification_status == "confirmed"
    html = admin_client.get(f"/jobs/{view.slug}/lineage").get_data(as_text=True)
    assert "Sizes used by each work item" in html
    assert "measurement: Bedroom drywall - Wall area" in html
    assert "pack default" in html
    assert "chosen on the form" in html


def test_missing_required_size_is_refused_with_a_plain_message(app, admin_client):
    store = _store(app)
    view = store.create_job("Missing size", "QA", "97201")
    store.db.commit()
    r = admin_client.post(f"/jobs/{view.slug}/work/new/framing.wall.interior",
                          data={"_csrf": CSRF, "length_ft": "", "spacing_in": "16"})
    assert r.status_code == 400
    assert "Enter Wall length (ft)." in r.get_data(as_text=True)
    assert _store(app).get(view.slug).row.work_items == []


def test_bad_choice_and_negative_size_are_refused(app, admin_client):
    store = _store(app)
    view = store.create_job("Bad values", "QA", "97201")
    store.db.commit()
    bad_choice = admin_client.post(f"/jobs/{view.slug}/work/new/framing.wall.interior",
                                   data={"_csrf": CSRF, "length_ft": "10", "spacing_in": "13"})
    assert bad_choice.status_code == 400
    negative = admin_client.post(f"/jobs/{view.slug}/work/new/concrete.flatwork",
                                 data={"_csrf": CSRF, "area_sf": "-5", "thickness_in": "4"})
    assert negative.status_code == 400 and "cannot be below 0" in negative.get_data(as_text=True)
    assert _store(app).get(view.slug).row.work_items == []


def test_unknown_assembly_is_404(admin_client):
    assert admin_client.get("/jobs/basement-chen/work/new/no.such.thing").status_code == 404


# --- R2 measurements fill inputs -------------------------------------------------

def _hand(client, slug, key, value, unit="ft", label=""):
    return client.post(f"/jobs/{slug}/measure/manual", headers={"HX-Request": "true"}, data={
        "_csrf": CSRF, "key": key, "value": value, "unit": unit, "label": label})


def test_confirmed_measurement_fills_a_matching_input(app, admin_client):
    store = _store(app)
    view = store.create_job("Use a measurement", "QA", "97201")
    store.db.commit()
    _hand(admin_client, view.slug, "", "24", unit="ft", label="Garage wall length")
    form = admin_client.get(f"/jobs/{view.slug}/work/new/framing.wall.exterior").get_data(as_text=True)
    assert "Garage wall length: 24 ft" in form
    r = admin_client.post(f"/jobs/{view.slug}/work/new/framing.wall.exterior", data={
        "_csrf": CSRF, "length_ft": "", "length_ft__measurement": "manual.1",
        "height_ft": "", "spacing_in": "16"})
    assert r.status_code == 302
    fresh = _store(app).get(view.slug)
    import json
    item = fresh.row.work_items[0]
    assert json.loads(item.inputs_json)["length_ft"] == "24"
    assert json.loads(item.input_sources_json)["length_ft"] == {"measurement": "manual.1"}
    html = admin_client.get(f"/jobs/{view.slug}/lineage").get_data(as_text=True)
    assert "measurement: Garage wall length" in html


def test_a_measurement_in_another_unit_cannot_fill_an_input(app, admin_client):
    store = _store(app)
    view = store.create_job("Unit guard", "QA", "97201")
    store.db.commit()
    _hand(admin_client, view.slug, "", "144", unit="in", label="Wall in inches")
    form = admin_client.get(f"/jobs/{view.slug}/work/new/framing.wall.exterior").get_data(as_text=True)
    assert "Wall in inches" not in form            # not offered for a feet input
    r = admin_client.post(f"/jobs/{view.slug}/work/new/framing.wall.exterior", data={
        "_csrf": CSRF, "length_ft__measurement": "manual.1", "spacing_in": "16"})
    assert r.status_code == 400
    assert _store(app).get(view.slug).row.work_items == []


def test_wall_a_from_measure_records_its_sources(app, admin_client):
    store = _store(app)
    view = store.create_job("Wall A sources", "QA", "97201")
    store.db.commit()
    _hand(admin_client, view.slug, "wall_a.length", "12")
    _hand(admin_client, view.slug, "wall_a.height", "8")
    admin_client.post(f"/jobs/{view.slug}/measure/apply", data={"_csrf": CSRF})
    html = admin_client.get(f"/jobs/{view.slug}/lineage").get_data(as_text=True)
    assert "measurement: Wall A - length" in html and "measurement: Wall A - height" in html


# --- R3 customer approval --------------------------------------------------------

from tests.conftest import login, make_end_user, seed_csrf  # noqa: E402


def _customer(app, slug="kitchen-smith", email="approver@test.local"):
    from webapp.models import Job
    user_id, email, password = make_end_user(app, email=email)
    db = app.extensions["session_factory"]()
    db.query(Job).filter_by(public_id=slug).one().owner_user_id = user_id
    db.commit(); db.close()
    c = app.test_client()
    assert login(c, email=email, password=password).status_code == 302
    seed_csrf(c)
    return c


def test_customer_approves_and_signs_and_the_job_is_won(app, admin_client):
    c = _customer(app)
    page = c.get("/portal/jobs/kitchen-smith").get_data(as_text=True)
    assert "Approve this proposal" in page
    r = c.post("/portal/jobs/kitchen-smith/approve",
               data={"_csrf": CSRF, "signer_name": "  Pat   Smith ", "agree": "yes"})
    assert r.status_code == 302
    from webapp.services import approvals
    store = _store(app)
    view = store.get("kitchen-smith")
    a = approvals.latest(store.db, view.row.id)
    assert a.signer_name == "Pat Smith" and a.revision_number == view.revision_number
    assert a.total and a.total.startswith("$")
    assert view.row.status == "won"
    after = c.get("/portal/jobs/kitchen-smith").get_data(as_text=True)
    assert "You approved this proposal" in after and "Signed as Pat Smith" in after
    assert "Approve and sign" not in after
    job = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    assert "approved by Pat Smith on" in job
    assert "I approved proposal" in admin_client.get("/admin/communications").get_data(as_text=True)


def test_approval_needs_a_name_and_the_box(app):
    c = _customer(app)
    no_box = c.post("/portal/jobs/kitchen-smith/approve", data={"_csrf": CSRF, "signer_name": "Pat Smith"})
    assert no_box.status_code == 400 and "Tick the box" in no_box.get_data(as_text=True)
    no_name = c.post("/portal/jobs/kitchen-smith/approve", data={"_csrf": CSRF, "signer_name": " ", "agree": "yes"})
    assert no_name.status_code == 400 and "Type your full name" in no_name.get_data(as_text=True)
    from webapp.services import approvals
    store = _store(app)
    assert approvals.latest(store.db, store.get("kitchen-smith").row.id) is None
    assert store.get("kitchen-smith").row.status != "won"


def test_customer_cannot_approve_someone_elses_job(app):
    c = _customer(app, slug="kitchen-smith")
    r = c.post("/portal/jobs/basement-chen/approve",
               data={"_csrf": CSRF, "signer_name": "Pat Smith", "agree": "yes"})
    assert r.status_code == 404


def test_admin_cannot_use_the_customer_approval(admin_client):
    r = admin_client.post("/portal/jobs/kitchen-smith/approve",
                          data={"_csrf": CSRF, "signer_name": "Owner", "agree": "yes"})
    assert r.status_code == 403


def test_approving_the_same_version_twice_records_one_approval(app):
    c = _customer(app)
    for _ in range(2):
        c.post("/portal/jobs/kitchen-smith/approve",
               data={"_csrf": CSRF, "signer_name": "Pat Smith", "agree": "yes"})
    from webapp.models import ProposalApproval
    store = _store(app)
    assert store.db.query(ProposalApproval).count() == 1


def test_a_reprice_after_approval_is_named_never_hidden(app, admin_client):
    c = _customer(app)
    c.post("/portal/jobs/kitchen-smith/approve",
           data={"_csrf": CSRF, "signer_name": "Pat Smith", "agree": "yes"})
    admin_client.post("/jobs/kitchen-smith/reprice", data={"_csrf": CSRF})
    job = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    assert "approved on" in job and "changed since (now version" in job
    page = c.get("/portal/jobs/kitchen-smith").get_data(as_text=True)
    assert "approved an earlier version" in page and "Approve and sign" in page


def test_portal_page_with_approval_still_leaks_no_internal_economics(app):
    import re
    c = _customer(app)
    c.post("/portal/jobs/kitchen-smith/approve",
           data={"_csrf": CSRF, "signer_name": "Pat Smith", "agree": "yes"})
    text = re.sub(r"<[^>]+>", " ", c.get("/portal/jobs/kitchen-smith").get_data(as_text=True)).lower()
    for word in ("margin", "markup", "overhead", "burden", "break even", "direct cost", "wage", "workers comp"):
        assert word not in text, word
