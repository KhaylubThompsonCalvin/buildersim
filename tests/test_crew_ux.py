"""Crew phone pages, design review fixes (2026-10-15).

REQ-CU1 Every crew page leads with the contractor's company (header and tab title); the job page has a brand line.
REQ-CU2 The pick list hides zero-quantity lines, counts only what is left ("1 item", "2 items"), and hides when empty.
REQ-CU3 Crew times read like a person says them: "8 AM to 4 PM", "8:30 AM".
REQ-CU4 The photo form asks for the unit and the stage before the camera button, stacked full width.
REQ-CU5 Turnover pack steps are short crew actions in plain English (3 to 6 each, no em dashes).
REQ-CU6 The photo-measure page uses plain labels ("Which one", "Measuring", "rough"), same ids and field names.
"""
from __future__ import annotations

import re
from datetime import time
from pathlib import Path
from types import SimpleNamespace

import yaml
from flask import render_template

from tests.test_crew_view import _job_id, _phone, _setup, _store
from webapp.services import crew as crew_service
from webapp.services import settings as settings_service

ROOT = Path(__file__).resolve().parent.parent


def _set_name(app, name):
    db = app.extensions["session_factory"]()
    settings_service.save_business(db, name=name, proposal_terms="Valid 30 days.")
    db.commit()


# --- REQ-CU1 ------------------------------------------------------------------

def test_crew_pages_lead_with_the_company(app, admin_client):
    _set_name(app, "Supreme Commercial Painters")
    _, token, _ = _setup(app, admin_client)
    phone = _phone(app)
    for url in (f"/crew/{token}", f"/crew/{token}/job/{_job_id(app)}"):
        html = phone.get(url).get_data(as_text=True)
        assert '<span class="company-name">Supreme Commercial Painters</span>' in html, url
        assert "Manors Bid</span> · crew" in html, url
        title = re.search(r"<title>(.*?)</title>", html, re.S).group(1)
        assert "Supreme Commercial Painters" in title, url


def test_default_company_adds_nothing(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    html = _phone(app).get(f"/crew/{token}/job/{_job_id(app)}").get_data(as_text=True)
    assert 'class="company-name"' not in html and "Manors Bid</span> · crew" in html


# --- REQ-CU2 ------------------------------------------------------------------

P = crew_service.Pick


def _render_job(app, work):
    job = SimpleNamespace(name="Unit 204", site_zip="97201", public_id="j1")
    with app.test_request_context("/"):
        return render_template("crew/job.html", token="t", member=None, job=job, work=work,
                               timer=None, issues=[], sent="", error="")


def test_pick_list_count_and_grammar(app):
    one = _render_job(app, [{"name": "Paint", "uuid": "u", "steps": [],
                             "picks": [P("Wall paint", "W", "2", "gal")]}])
    assert "(1 item to load)" in one
    two = _render_job(app, [{"name": "Paint", "uuid": "u", "steps": [],
                             "picks": [P("Wall paint", "W", "2", "gal"), P("Primer", "PR", "1", "gal")]}])
    assert "(2 items to load)" in two
    none = _render_job(app, [{"name": "Paint", "uuid": "u", "steps": [], "picks": []}])
    assert "Pick list" not in none


def test_zero_quantity_lines_are_dropped(app):
    line = lambda d, q: SimpleNamespace(description=d, sku=d, qty=q, unit="ea")  # noqa: E731
    item = SimpleNamespace(id="u1", material_lines=[line("Kitchen cabinets", 0), line("Bath cabinets", 2)])
    row = SimpleNamespace(item_uuid="u1", assembly_id="a", name="Cabinets")
    store = SimpleNamespace(
        view=lambda job: SimpleNamespace(revisions=[1], job=SimpleNamespace(work_items=[item])),
        assembly=lambda aid: SimpleNamespace(steps=[]))
    db = app.extensions["session_factory"]()
    work = crew_service.work_view(db, store, SimpleNamespace(id=-1, work_items=[row]))
    assert [p.description for p in work[0]["picks"]] == ["Bath cabinets"]


# --- REQ-CU3 ------------------------------------------------------------------

def test_clock_reads_like_a_person_says_it():
    assert crew_service.clock("08:00") == "8 AM"
    assert crew_service.clock("16:00") == "4 PM"
    assert crew_service.clock("08:30") == "8:30 AM"
    assert crew_service.clock(time(12, 0)) == "12 PM"
    assert crew_service.clock(time(0, 15)) == "12:15 AM"
    assert crew_service.clock(None) == ""


def test_day_page_shows_plain_times(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    html = _phone(app).get(f"/crew/{token}").get_data(as_text=True)
    assert "8 AM to 4 PM" in html and "08:00" not in html


# --- REQ-CU4 ------------------------------------------------------------------

def test_unit_and_stage_come_before_the_camera(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    html = _phone(app).get(f"/crew/{token}/job/{_job_id(app)}").get_data(as_text=True)
    form = html[html.index('id="crew-photo"'):]
    assert form.index('name="unit"') < form.index("Take a photo")
    assert form.index('name="stage"') < form.index("Take a photo")
    assert 'placeholder="Unit, e.g. 204"' in form
    assert "display:flex" not in form.split("Take a photo")[0]


# --- REQ-CU5 ------------------------------------------------------------------

def test_turnover_steps_are_short_crew_actions():
    for name in ("apartment_paint", "cleaning", "cabinets", "addons"):
        steps = yaml.safe_load((ROOT / "data/assemblies/turnover" / f"{name}.yaml").read_text("utf-8"))["steps"]
        assert 3 <= len(steps) <= 6, name
        text = " ".join(steps)
        assert "—" not in text, name
        for contract_word in ("published", "Agreed", "priced", "surcharge"):
            assert contract_word not in text, (name, contract_word)


# --- REQ-CU6 ------------------------------------------------------------------

def test_capture_labels_are_plain_but_ids_stay():
    src = (ROOT / "webapp/templates/phone/capture.html").read_text("utf-8")
    assert ">Number <" not in src and ">Number\n" not in src
    assert "Which size" not in src and "low confidence" not in src
    assert "Which one (1, 2...)" in src and "Measuring" in src and "rough" in src
    for keep in ('id="pm-number"', 'name="number"', 'id="pm-part"', 'id="number-field"', 'id="pm-number-field"'):
        assert keep in src


def test_rate_card_work_reads_as_a_work_list(app, admin_client):
    """Painting and cleaning are services: the crew sees a work list with plural units (found in the 2026-10-15 recheck)."""
    from webapp.services import crew as crew_service
    assert crew_service.plural("door", "3") == "doors" and crew_service.plural("door", "1") == "door"
    assert crew_service.plural("repair", "2") == "repairs" and crew_service.plural("ea", "3") == "ea"
